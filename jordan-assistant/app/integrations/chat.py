"""Google Chat API integration — polling and reply."""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

import googleapiclient.discovery
from googleapiclient.errors import HttpError

from app.integrations.google_auth import get_credentials

logger = logging.getLogger(__name__)

CHAT_VERSION = "v1"

_cached_service: Any = None


def _service() -> Any:
    global _cached_service
    if _cached_service is None:
        creds = get_credentials()
        _cached_service = googleapiclient.discovery.build(
            "chat", CHAT_VERSION, credentials=creds, cache_discovery=False
        )
    return _cached_service


def find_direct_message(user_email: str) -> Optional[str]:
    """Return space.name for the DM between Jordan and user_email, or None."""
    try:
        resp = _service().spaces().findDirectMessage(
            name=f"users/{user_email}"
        ).execute()
        return resp.get("name")
    except HttpError as exc:
        if exc.status_code == 404:
            return None
        raise


def get_member_resource_name(space_name: str, user_email: str) -> Optional[str]:
    """Return the member's resource name (users/12345...) for identity filtering."""
    try:
        members = _service().spaces().members().list(
            parent=space_name, pageSize=100
        ).execute()
        for m in members.get("memberships", []):
            member = m.get("member", {})
            if member.get("type") == "HUMAN" and user_email.lower() in (
                member.get("displayName", "").lower(),
                member.get("name", "").lower(),
            ):
                return member.get("name")
        # Fallback: try direct get
        resp = _service().spaces().members().get(
            name=f"{space_name}/members/{user_email}"
        ).execute()
        return resp.get("member", {}).get("name")
    except HttpError as exc:
        if exc.status_code in (403, 404):
            return None
        raise


def list_messages_since(space_name: str, since_time: str) -> list[dict]:
    """Fetch all messages in space newer than since_time (RFC 3339)."""
    svc = _service()
    messages: list[dict] = []
    page_token = None
    while True:
        req = svc.spaces().messages().list(
            parent=space_name,
            filter=f'createTime > "{since_time}"',
            orderBy="createTime asc",
            pageSize=100,
            **({"pageToken": page_token} if page_token else {}),
        )
        resp = req.execute()
        messages.extend(resp.get("messages", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return messages


def send_message(space_name: str, text: str, request_id: str) -> dict:
    """Send a text message to the space; uses requestId for idempotent retry."""
    return _service().spaces().messages().create(
        parent=space_name,
        body={"text": text},
        messageId=None,
        # requestId deduplicates retries on the same outgoing message
        **{"requestId": request_id},
    ).execute()
