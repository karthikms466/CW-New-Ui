"""Sign-off from the Live Jordan inbox page (the "Sign off" button).

This mirrors the unauthenticated /api/v1/public/history endpoint the same page
reads, so it is OFF unless PUBLIC_SIGNOFF_ENABLED=true. It can only do one thing:
release a reply that is already waiting for sign-off (the configured reply, with
its configured Word document, to the original sender). Anything else, such as a
different scenario or an email that is not waiting, is refused, and a message
can be approved only once.
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.config import settings
from app.services import approvals as approval_svc
from app.services.approvals import ApprovalError

logger = logging.getLogger(__name__)
router = APIRouter()


class InboxSignOff(BaseModel):
    message_id: str
    scenario_id: Optional[str] = None
    approved_by: str   # the signed-in demo user's email, from the inbox page


@router.post("/api/v1/public/sign-off")
def inbox_sign_off(body: InboxSignOff):
    if not settings.public_signoff_enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "sign-off from the inbox is not enabled")

    approver = body.approved_by.strip().lower()
    if not approver.endswith("@" + settings.workspace_domain.lower()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"sign-off needs a {settings.workspace_domain} account")

    try:
        result = approval_svc.approve(
            body.message_id,
            approved_by=approver,
            source="inbox_button",
            scenario_id=body.scenario_id,
        )
    except ApprovalError as exc:
        raise HTTPException(exc.status_code, exc.detail)
    return {"success": True, **result}
