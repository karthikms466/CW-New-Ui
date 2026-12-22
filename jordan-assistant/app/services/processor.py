"""Orchestrate processing of one inbound Chat or Gmail message.

Order of work (spec section 5.3): the Google-side message is sent first and the
Context Weave conversation (history record, with goal, creation and trace) is only
written after the send succeeded. The one exception is an email that needs sign-off:
its pending conversation is created on arrival, with no reply, and is updated in
place when the sign-off arrives.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.config import settings
from app.integrations import chat as chat_api
from app.integrations import directory
from app.integrations import gmail as gmail_api
from app.models import HistoryRecord, ProcessingStatus, utcnow
from app.services import approvals as approval_svc
from app.services import attachments as attach_svc
from app.services import history as hist_svc
from app.services import processing_state as ps
from app.services.matcher import (
    METHOD_FALLBACK,
    build_trace,
    fallback_text,
    match_chat_detailed,
    match_gmail_detailed,
    render_template,
    scenario_details,
    sender_context,
)
from app.services.scenario_loader import get_questions

logger = logging.getLogger(__name__)

DEMO_PREFIX = " "


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def resolve_sender(email: str, display_name: str = "") -> dict[str, str]:
    """Placeholder values for a sender, using the Google Directory when it answers."""
    return sender_context(email, display_name, directory.lookup(email))


def reply_delay_remaining(
    received_at: Optional[str],
    delay_seconds: Optional[float],
    now: Optional[datetime] = None,
) -> float:
    """Seconds still to wait so the reply goes out ~delay_seconds after the message.

    The delay is counted from when the message was sent, not from when it was
    picked up, so time already spent polling and matching is not added on top.
    """
    delay = float(delay_seconds or 0)
    if delay <= 0:
        return 0.0
    if not received_at:
        return delay
    try:
        sent = datetime.fromisoformat(str(received_at).replace("Z", "+00:00"))
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=timezone.utc)
    except ValueError:
        return delay
    elapsed = ((now or datetime.now(timezone.utc)) - sent).total_seconds()
    return max(0.0, min(delay, delay - elapsed))


def _chat_delay(scenario: Optional[dict], questions: dict) -> float:
    if scenario:
        value = (scenario.get("reply") or {}).get("delay_seconds")
    else:
        value = (questions.get("fallback_reply") or {}).get("delay_seconds")
    return settings.default_chat_delay_seconds if value is None else float(value)


def _log(record: HistoryRecord, event: str) -> None:
    record.events.append({"at": utcnow(), "event": event})


def _iso_from_ms(ms: int) -> Optional[str]:
    if not ms:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


def _cw_email_fields(scenario: Optional[dict], ctx: dict[str, str], stage: str) -> dict:
    """Goal, creation and needs-you for an email scenario at one stage.

    stage: "pending" (sign-off not given yet), "done" (reply sent).
    Every value comes from the scenario's context_weave block.
    """
    cw = (scenario or {}).get("context_weave") or {}
    files = ((scenario or {}).get("reply") or {}).get("attachments") or []
    needs_sign_off = bool(cw.get("needs_sign_off"))
    pending = stage == "pending"
    goal = None
    if cw.get("goal_opened"):
        goal = {
            "title": render_template(cw["goal_opened"], ctx),
            "routine": cw.get("routine"),
            "status": "waiting" if pending else "finished",
        }
    creation = None
    if cw.get("creation"):
        creation = {
            "title": render_template(cw["creation"], ctx),
            "file": files[0] if files else None,
            "status": "draft" if pending else ("signed_off" if needs_sign_off else "final"),
        }
    return {
        "goal": goal,
        "creation": creation,
        "needsYou": ["Sign off"] if pending and needs_sign_off else [],
        "needsSignOff": needs_sign_off,
        "onArrival": render_template(cw["on_arrival"], ctx) if cw.get("on_arrival") else None,
        "onSignOff": render_template(cw["on_sign_off"], ctx) if cw.get("on_sign_off") else None,
    }


# ---------------------------------------------------------------------------
# Google Chat
# ---------------------------------------------------------------------------

def process_chat_message(
    space_name: str,
    msg: dict,
    sender_email: str,
    sender_display: str,
) -> None:
    """Process one Chat message dict from the API."""
    provider_msg_id = msg.get("name", "")
    text = (msg.get("text") or "").strip()
    if not text:
        return

    # --- Claim ---
    state = ps.claim("chat", provider_msg_id)
    if state is None:
        return  # duplicate
    if state.status not in (ProcessingStatus.RECEIVED.value,
                            ProcessingStatus.WAITING_FOR_ATTACHMENT.value):
        return  # already processed

    # --- Match (deterministic: exact question, then keywords, else the fallback) ---
    questions = get_questions()
    scenario, method = match_chat_detailed(text, questions.get("chat", []))
    ctx = resolve_sender(sender_email, sender_display)
    details = scenario_details(scenario, questions.get("version"), questions)
    answer = render_template(scenario["reply"]["text"], ctx) if scenario else fallback_text(questions)
    reply_text = DEMO_PREFIX + answer

    record = HistoryRecord(
        messageId=provider_msg_id,
        userEmail=sender_email,
        channel="chat",
        sender=sender_email,
        assistant=settings.assistant_email,
        question=text,
        answer=answer,
        replyText=reply_text,
        receivedAt=msg.get("createTime"),
        spaceName=space_name,
        outgoingRequestId=state.outgoing_request_id or str(uuid.uuid4()),
        matchMethod=method or METHOD_FALLBACK,
        trace=build_trace(scenario, ctx, method, questions),
        **details,
    )
    _log(record, f"received {msg.get('createTime') or ''}".strip())
    _log(record, f"matched method={record.matchMethod} scenario={record.scenarioId or 'none'}")

    if not settings.reply_enabled:
        record.status = ProcessingStatus.REPLIED.value
        hist_svc.save_record(record)
        logger.info("chat.dry_run msg=%s", provider_msg_id)
        return

    # --- Wait so the reply lands ~delay_seconds after the message (about 4 s) ---
    wait = reply_delay_remaining(msg.get("createTime"), _chat_delay(scenario, questions))
    if wait > 0:
        time.sleep(wait)

    if not ps.mark_sending("chat", provider_msg_id):
        logger.warning("chat.failed_to_claim_sending msg=%s", provider_msg_id)
        return

    try:
        sent = chat_api.send_message(space_name, reply_text, record.outgoingRequestId)
        provider_reply_id = sent.get("name", "")
        ps.mark_sent_pending_storage("chat", provider_msg_id, provider_reply_id)
        record.providerReplyId = provider_reply_id
        record.status = ProcessingStatus.REPLIED.value
        _log(record, "reply sent")
        # The Context Weave conversation is created only after the send succeeded.
        hist_svc.save_record(record)
        ps.mark_replied("chat", provider_msg_id, record.id)
        logger.info("chat.replied msg=%s method=%s scenario=%s",
                    provider_msg_id, record.matchMethod, record.scenarioId)
    except Exception as exc:
        ps.mark_send_uncertain("chat", provider_msg_id, str(exc))
        logger.exception("chat.send_failed msg=%s", provider_msg_id)


# ---------------------------------------------------------------------------
# Gmail
# ---------------------------------------------------------------------------

def process_gmail_message(msg: "gmail_api.GmailMessage") -> None:
    """Process one GmailMessage from the API."""
    provider_msg_id = msg.id

    # Reject automated / bulk / mismatched reply-to
    if msg.is_automated() or msg.is_bulk() or msg.has_different_reply_to():
        return

    if not settings.is_allowed_user(msg.sender_email):
        return

    # --- Claim ---
    state = ps.claim("gmail", provider_msg_id)
    if state is None:
        existing = ps.load("gmail", provider_msg_id)
        if existing and existing.status in (
            ProcessingStatus.REPLIED.value,
            ProcessingStatus.FAILED.value,
        ):
            return
        state = existing
    if state is None:
        return

    # Already fully processed
    if state.status == ProcessingStatus.REPLIED.value:
        return

    # Waiting for sign-off with no valid approval yet: nothing to do, and nothing to
    # save again. (A pending conversation is written once, on arrival.)
    if (state.status == ProcessingStatus.WAITING_FOR_SIGN_OFF.value
            and not approval_svc.get_valid(provider_msg_id, state.scenario_id)):
        return

    # --- Match ---
    questions = get_questions()
    scenario, method = match_gmail_detailed(msg.subject, msg.body, questions)
    ctx = resolve_sender(msg.sender_email, msg.sender_display)
    details = scenario_details(scenario, questions.get("version"), questions)
    attachment_names = list((scenario or {}).get("reply", {}).get("attachments", []) or [])
    needs_sign_off = bool(scenario and (scenario.get("context_weave") or {}).get("needs_sign_off"))
    received_at = _iso_from_ms(msg.internal_date_ms) or utcnow()

    def build_record(stage: str, **extra) -> HistoryRecord:
        rec = HistoryRecord(
            messageId=provider_msg_id,
            userEmail=msg.sender_email,
            channel="gmail",
            sender=msg.sender_email,
            assistant=settings.assistant_email,
            subject=msg.subject,
            question=msg.body,
            receivedAt=received_at,
            threadId=msg.thread_id,
            attachments=attachment_names,
            matchMethod=method or METHOD_FALLBACK,
            trace=build_trace(scenario, ctx, method, questions),
            **_cw_email_fields(scenario, ctx, stage),
            **details,
            **extra,
        )
        _log(rec, "received")
        _log(rec, f"matched method={rec.matchMethod} scenario={rec.scenarioId or 'none'}")
        return rec

    # --- Sign-off check (needs_sign_off scenarios, e.g. the committee note) ---
    approval = None
    if needs_sign_off:
        approval = approval_svc.get_valid(provider_msg_id, scenario.get("id"))
        if approval is None:
            # Arrival: no reply is sent. Create the pending Context Weave conversation
            # with the sender's message only, the goal waiting, the draft in Creations
            # and "Sign off" in Needs you.
            record = build_record("pending", status=ProcessingStatus.WAITING_FOR_SIGN_OFF.value)
            if record.creation and attachment_names and not attach_svc.exists(attachment_names[0]):
                record.creation["status"] = "missing"
                logger.warning("gmail.draft_document_missing file=%s", attachment_names[0])
            _log(record, "pending: waiting for sign-off in Context Weave")
            hist_svc.upsert_by_message(record)
            ps.mark_waiting_sign_off("gmail", provider_msg_id,
                                     scenario["id"], questions.get("version", ""))
            logger.info("gmail.waiting_sign_off msg=%s scenario=%s", provider_msg_id, scenario["id"])
            return

    # --- Attachments: the document must exist before anything is sent ---
    attachment_data: list[tuple[str, bytes]] = []
    for name in attachment_names:
        try:
            attachment_data.append((name, attach_svc.get_attachment_bytes(name)))
        except Exception:
            ps.mark_waiting_attachment("gmail", provider_msg_id)
            record = build_record("pending", status=ProcessingStatus.WAITING_FOR_ATTACHMENT.value)
            _log(record, f"waiting: attachment {name} not found")
            hist_svc.upsert_by_message(record)
            logger.warning("gmail.missing_attachment file=%s", name)
            return

    # --- Build reply ---
    reply_template = (scenario["reply"].get("body") or scenario["reply"].get("text", "")
                      if scenario else "")
    answer = render_template(reply_template, ctx) if scenario else fallback_text(questions)
    # Replace Jordan signature with VRIO Assistant (source-parity)
    reply_text = DEMO_PREFIX + answer.replace("\nJordan\n", "\nVRIO Assistant\n").rstrip()

    record = build_record(
        "done",
        answer=answer,
        replyText=reply_text,
        outgoingRequestId=state.outgoing_request_id or str(uuid.uuid4()),
    )
    if approval:
        record.approval = {
            "by": approval.get("approved_by"),
            "at": approval.get("approved_at"),
            "source": approval.get("source"),
        }
        _log(record, f"signed off by {approval.get('approved_by')} via {approval.get('source')}")

    if not settings.reply_enabled:
        record.status = ProcessingStatus.REPLIED.value
        hist_svc.upsert_by_message(record)
        logger.info("gmail.dry_run msg=%s", provider_msg_id)
        return

    # A reply that already went out (stored send id, or found in the thread after an
    # uncertain send) is reconciled into the conversation and never sent again.
    sent_id = ""
    if state.status in (ProcessingStatus.SENT_PENDING_STORAGE.value,
                        ProcessingStatus.SEND_UNCERTAIN.value,
                        ProcessingStatus.SENDING.value):
        sent_id = state.provider_reply_id or ""
        if not sent_id:
            try:
                sent_id = gmail_api.find_sent_reply(msg, settings.assistant_email)
            except Exception:
                logger.exception("gmail.reconcile_lookup_failed msg=%s", provider_msg_id)
                return  # cannot rule out a sent reply: do not risk a duplicate
    if sent_id:
        record.providerReplyId = sent_id
        record.status = ProcessingStatus.REPLIED.value
        _log(record, "reconciled: reply had already been sent")
        hist_svc.upsert_by_message(record)
        ps.mark_replied("gmail", provider_msg_id, record.id)
        if approval:
            approval_svc.consume(provider_msg_id)
        return

    if not ps.mark_sending("gmail", provider_msg_id):
        logger.warning("gmail.failed_to_claim_sending msg=%s", provider_msg_id)
        return

    try:
        # Exactly one reply, in the original Gmail thread.
        provider_reply_id = gmail_api.send_reply(
            msg, reply_text, settings.assistant_email, attachment_data
        )
        ps.mark_sent_pending_storage("gmail", provider_msg_id, provider_reply_id)
        record.providerReplyId = provider_reply_id
        record.status = ProcessingStatus.REPLIED.value
        _log(record, "reply sent")
        # Goal is finished only now that the send succeeded; an approved conversation
        # is updated in place rather than duplicated.
        hist_svc.upsert_by_message(record)
        ps.mark_replied("gmail", provider_msg_id, record.id)
        if approval:
            approval_svc.consume(provider_msg_id)
        logger.info("gmail.replied msg=%s method=%s scenario=%s",
                    provider_msg_id, record.matchMethod, record.scenarioId)
    except Exception as exc:
        ps.mark_send_uncertain("gmail", provider_msg_id, str(exc))
        logger.exception("gmail.send_failed msg=%s", provider_msg_id)
