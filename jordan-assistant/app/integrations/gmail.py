"""Gmail API integration — polling and reply with MIME threading."""

from __future__ import annotations

import base64
import email as email_lib
import email.mime.application
import email.mime.multipart
import email.mime.text
import email.utils
import logging
import re
import uuid
from typing import Any, Optional

import googleapiclient.discovery
from googleapiclient.errors import HttpError

from app.integrations.google_auth import get_credentials

logger = logging.getLogger(__name__)


_cached_service: Any = None


def _service() -> Any:
    global _cached_service
    if _cached_service is None:
        creds = get_credentials()
        _cached_service = googleapiclient.discovery.build(
            "gmail", "v1", credentials=creds, cache_discovery=False
        )
    return _cached_service


def get_profile() -> dict:
    return _service().users().getProfile(userId="me").execute()


def _decode_header_value(value: str) -> str:
    return str(email_lib.header.make_header(email_lib.header.decode_header(value)))


def _extract_email(value: str) -> str:
    raw = str(value or "").strip().lower()
    m = re.search(r'<([^<>]+)>', raw)
    return (m.group(1) if m else raw).strip()


def _get_header(headers: list[dict], name: str) -> str:
    name_lower = name.lower()
    for h in headers:
        if h.get("name", "").lower() == name_lower:
            return h.get("value", "")
    return ""


def _decode_body(msg_data: dict) -> str:
    """Extract plain-text body from a Gmail message payload."""
    payload = msg_data.get("payload", {})

    def _walk(part: dict) -> str:
        mime_type = part.get("mimeType", "")
        if mime_type == "text/plain":
            data = part.get("body", {}).get("data", "")
            if data:
                return base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
        for sub in part.get("parts", []):
            result = _walk(sub)
            if result:
                return result
        return ""

    return _walk(payload)


class GmailMessage:
    def __init__(self, data: dict):
        self._data = data
        headers = data.get("payload", {}).get("headers", [])
        self.id: str = data["id"]
        self.thread_id: str = data.get("threadId", "")
        self.from_header: str = _get_header(headers, "From")
        self.to_header: str = _get_header(headers, "To")
        self.subject: str = _get_header(headers, "Subject")
        self.message_id_header: str = _get_header(headers, "Message-ID")
        self.references: str = _get_header(headers, "References")
        self.in_reply_to: str = _get_header(headers, "In-Reply-To")
        self.auto_submitted: str = _get_header(headers, "Auto-Submitted")
        self.list_id: str = _get_header(headers, "List-Id")
        self.reply_to: str = _get_header(headers, "Reply-To")
        self.precedence: str = _get_header(headers, "Precedence")
        self.sender_email: str = _extract_email(self.from_header)
        self.sender_display: str = (
            self.from_header.split("<")[0].strip().strip('"')
            if "<" in self.from_header else ""
        )
        self.body: str = _decode_body(data)
        # Date as epoch ms from internalDate
        self.internal_date_ms: int = int(data.get("internalDate", 0))

    def is_automated(self) -> bool:
        auto = (self.auto_submitted or "").strip().lower()
        return bool(auto) and auto != "no"

    def is_bulk(self) -> bool:
        return bool(self.list_id) or (self.precedence or "").lower() in ("bulk", "list", "junk")

    def has_different_reply_to(self) -> bool:
        rt = _extract_email(self.reply_to)
        return bool(rt) and rt != self.sender_email


def list_messages(
    user_email: str,
    assistant_email: str,
    activation_epoch_ms: int,
    should_fetch=None,
) -> list[GmailMessage]:
    """List candidate inbound messages since activation from approved user.

    `should_fetch(message_id) -> bool`, when given, is asked before each message body
    is downloaded, so messages that need no more work are not re-read every pass.
    """
    svc = _service()
    activation_secs = activation_epoch_ms // 1000
    query = f"in:inbox from:{user_email} to:{assistant_email} after:{activation_secs}"
    messages: list[GmailMessage] = []
    page_token = None

    while True:
        resp = svc.users().messages().list(
            userId="me",
            q=query,
            pageToken=page_token,
            maxResults=50,
        ).execute()
        for m in resp.get("messages", []):
            if should_fetch is not None and not should_fetch(m["id"]):
                continue
            try:
                full = svc.users().messages().get(
                    userId="me", id=m["id"], format="full"
                ).execute()
                messages.append(GmailMessage(full))
            except HttpError as exc:
                logger.warning("gmail.message_fetch_failed id=%s status=%s", m["id"], exc.status_code)
        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    return messages


def build_reply(
    original: GmailMessage,
    reply_body: str,
    assistant_email: str,
    attachments: list[tuple[str, bytes]],  # (filename, bytes)
) -> str:
    """Build a base64url-encoded RFC 2822 reply message."""
    if attachments:
        msg: email_lib.mime.base.MIMEBase = email.mime.multipart.MIMEMultipart("mixed")
        msg.attach(email.mime.text.MIMEText(reply_body, "plain", "utf-8"))
        for filename, data in attachments:
            part = email.mime.application.MIMEApplication(data, Name=filename)
            part["Content-Disposition"] = f'attachment; filename="{filename}"'
            msg.attach(part)
    else:
        msg = email.mime.text.MIMEText(reply_body, "plain", "utf-8")

    msg["From"] = assistant_email
    msg["To"] = original.sender_email
    msg["Subject"] = (
        original.subject if original.subject.startswith("Re:")
        else f"Re: {original.subject}"
    )
    msg["In-Reply-To"] = original.message_id_header
    refs = f"{original.references} {original.message_id_header}".strip()
    msg["References"] = refs
    msg["Auto-Submitted"] = "auto-replied"

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
    return raw


def find_sent_reply(original: GmailMessage, assistant_email: str) -> str:
    """Id of a reply Jordan already sent in the original thread, or "" if none.

    Used before re-sending after an uncertain send, so a reply that did go out is
    never sent twice.
    """
    svc = _service()
    thread = svc.users().threads().get(
        userId="me", id=original.thread_id, format="metadata",
        metadataHeaders=["From"],
    ).execute()
    me = assistant_email.lower()
    for m in thread.get("messages", []):
        headers = m.get("payload", {}).get("headers", [])
        sender = _extract_email(_get_header(headers, "From"))
        if sender == me and int(m.get("internalDate", 0)) >= original.internal_date_ms and m.get("id") != original.id:
            return m["id"]
    return ""


def send_reply(
    original: GmailMessage,
    reply_body: str,
    assistant_email: str,
    attachments: list[tuple[str, bytes]],
) -> str:
    """Send reply in original thread. Returns provider message ID."""
    raw = build_reply(original, reply_body, assistant_email, attachments)
    svc = _service()
    sent = svc.users().messages().send(
        userId="me",
        body={"raw": raw, "threadId": original.thread_id},
    ).execute()
    return sent.get("id", "")
