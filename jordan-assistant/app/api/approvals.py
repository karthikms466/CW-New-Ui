"""Admin approval endpoint for sign-off workflow."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.models import ApprovalRequest
from app.security import require_admin
from app.services import approvals as approval_svc
from app.services.approvals import ApprovalError

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/api/v1/admin/approvals/{record_id}")
def approve_record(
    record_id: str,
    body: ApprovalRequest,
    admin: str = Depends(require_admin),
):
    if body.decision != "approve":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "decision must be 'approve'")
    if body.record_id != record_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "record_id mismatch")

    # record_id is the provider_message_id (Gmail message ID)
    try:
        result = approval_svc.approve(record_id, approved_by=admin, source="admin_api")
    except ApprovalError as exc:
        raise HTTPException(exc.status_code, exc.detail)
    return {"success": True, "record_id": record_id, **result}
