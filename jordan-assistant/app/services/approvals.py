"""Sign-off approvals for scenarios that wait for Context Weave (needs_sign_off).

An approval is stored once per Gmail message, tied to the scenario the message
matched. The worker only sends the reply when the approval's scenario id equals
the matched scenario, and consumes it so it cannot be applied twice.
"""

from __future__ import annotations

import logging
from typing import Optional

from app.integrations.s3 import approval_key, get_object, put_new, put_unconditional
from app.models import ProcessingStatus, utcnow
from app.services import history as hist_svc
from app.services import processing_state as ps

logger = logging.getLogger(__name__)


class ApprovalError(Exception):
    """Carries the HTTP status the API should answer with."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def resolve_message_id(message_id: Optional[str], conversation_id: Optional[str]) -> str:
    """Find the Gmail message id from a message id or a conversation (history record) id."""
    if message_id:
        return message_id
    if conversation_id:
        rec = hist_svc.find_by_id("gmail", conversation_id)
        if rec:
            return rec.messageId
        raise ApprovalError(404, "unknown conversation")
    raise ApprovalError(400, "message_id or conversation_id required")


def approve(
    message_id: str,
    *,
    approved_by: str,
    source: str,
    scenario_id: Optional[str] = None,
    event_id: Optional[str] = None,
) -> dict:
    """Record an approval for a message that is waiting for sign-off.

    Raises ApprovalError for an unknown message, a scenario mismatch, or a message
    that is not waiting. Returns {"status": approved|already_approved|already_processed}.
    """
    state = ps.load("gmail", message_id)
    if state is None:
        raise ApprovalError(404, "unknown message")
    if state.status == ProcessingStatus.REPLIED.value:
        return {"status": "already_processed", "scenario_id": state.scenario_id}
    if state.status != ProcessingStatus.WAITING_FOR_SIGN_OFF.value:
        raise ApprovalError(409, f"message is not waiting for sign-off ({state.status})")
    if scenario_id and state.scenario_id and scenario_id != state.scenario_id:
        raise ApprovalError(409, "scenario does not match this conversation")

    key = approval_key(message_id)
    body = {
        "record_id": message_id,
        "scenario_id": state.scenario_id,
        "scenario_version": state.scenario_version,
        "decision": "approve",
        "approved_by": approved_by,
        "approved_at": utcnow(),
        "source": source,
        "event_id": event_id,
        "consumed_at": None,
    }
    if put_new(key, body):
        logger.info("approvals.approved source=%s scenario=%s", source, state.scenario_id)
        return {"status": "approved", "scenario_id": state.scenario_id}

    existing = get_object(key) or {}
    if existing.get("scenario_id") and existing.get("decision") == "approve":
        return {"status": "already_approved", "scenario_id": existing.get("scenario_id")}
    # Legacy approval written without a scenario id: replace it with a valid one.
    put_unconditional(key, body)
    return {"status": "approved", "scenario_id": state.scenario_id}


def get_valid(message_id: str, scenario_id: Optional[str]) -> Optional[dict]:
    """The unconsumed approval for this message and scenario, or None."""
    approval = get_object(approval_key(message_id))
    if not approval or approval.get("decision") != "approve":
        return None
    if approval.get("consumed_at"):
        return None
    if not scenario_id or approval.get("scenario_id") != scenario_id:
        return None
    return approval


def consume(message_id: str) -> None:
    """Mark the approval used so a repeated event cannot trigger a second reply."""
    key = approval_key(message_id)
    approval = get_object(key)
    if approval and not approval.get("consumed_at"):
        approval["consumed_at"] = utcnow()
        put_unconditional(key, approval)
