"""Context Weave -> integration bridge: sign-off event listener.

Context Weave calls this when a person signs off the draft in Inbox > Needs you >
Sign off. The call is authenticated with an HMAC-SHA256 signature of the raw body
(header X-CW-Signature: sha256=<hex>) using the shared secret CW_WEBHOOK_SECRET.
The worker then sends the Gmail reply on the next pass.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging

from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import ValidationError

from app.config import settings
from app.integrations.s3 import get_object, put_new, webhook_event_key
from app.models import SignOffEvent, utcnow
from app.services import approvals as approval_svc
from app.services.approvals import ApprovalError

logger = logging.getLogger(__name__)
router = APIRouter()


def signature_valid(secret: str, raw_body: bytes, header_value: str | None) -> bool:
    if not secret or not header_value:
        return False
    supplied = header_value.strip()
    if supplied.lower().startswith("sha256="):
        supplied = supplied[7:]
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied)


@router.post("/api/v1/webhooks/context-weave/sign-off")
async def context_weave_sign_off(
    request: Request,
    x_cw_signature: str | None = Header(default=None),
):
    secret = settings.context_weave_webhook_secret
    if not secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "sign-off webhook is not configured")

    raw = await request.body()
    if not signature_valid(secret, raw, x_cw_signature):
        logger.warning("webhook.sign_off.bad_signature")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid signature")

    try:
        event = SignOffEvent(**json.loads(raw))
    except (ValueError, ValidationError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid event")
    if event.decision != "approve":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "decision must be 'approve'")

    # The same event delivered twice is acknowledged but applied once. The event is
    # only remembered after it succeeds, so Context Weave can retry a failed delivery.
    event_key = webhook_event_key(event.event_id)
    if get_object(event_key):
        return {"success": True, "status": "duplicate_event"}

    try:
        message_id = approval_svc.resolve_message_id(event.message_id, event.conversation_id)
        result = approval_svc.approve(
            message_id,
            approved_by=event.approved_by or "context-weave",
            source="context_weave_webhook",
            scenario_id=event.scenario_id,
            event_id=event.event_id,
        )
    except ApprovalError as exc:
        raise HTTPException(exc.status_code, exc.detail)
    put_new(event_key, {"event_id": event.event_id, "received_at": utcnow(), "result": result.get("status")})
    return {"success": True, **result}
