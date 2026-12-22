"""Inbox read API — conversation history from S3."""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.integrations.s3 import get_object, history_channel_key
from app.models import InboxConversation, InboxResponse, utcnow
from app.security import get_current_user, require_admin
from app.services.history import load_all, load_all_for_user, list_users

logger = logging.getLogger(__name__)
router = APIRouter()


def _to_conversation(r) -> InboxConversation:
    return InboxConversation(
        id=r.id,
        messageId=r.messageId,
        userEmail=r.userEmail,
        channel=r.channel,
        sender=r.sender,
        subject=r.subject,
        question=r.question,
        answer=r.answer,
        replyText=r.replyText,
        timestamp=r.timestamp,
        receivedAt=r.receivedAt,
        status=r.status,
        scenarioId=r.scenarioId,
        contextWeaveTag=r.contextWeaveTag,
        attachments=r.attachments,
    )


PENDING_STATUSES = {
    "WAITING_FOR_SIGN_OFF", "WAITING_FOR_ATTACHMENT", "SENDING",
    "SENT_PENDING_STORAGE", "SEND_UNCERTAIN",
}


def _build_response(records, user_email: str, channel: Optional[str] = None) -> InboxResponse:
    if channel and channel != "all":
        records = [r for r in records if r.channel == channel]

    conversations = sorted(
        [_to_conversation(r) for r in records],
        key=lambda c: c.timestamp,
        reverse=True,
    )
    return InboxResponse(
        userEmail=user_email,
        total=len(conversations),
        chatCount=sum(1 for c in conversations if c.channel == "chat"),
        gmailCount=sum(1 for c in conversations if c.channel == "gmail"),
        pendingCount=sum(1 for c in conversations if c.status in PENDING_STATUSES),
        updatedAt=utcnow(),
        conversations=conversations,
    )


@router.get("/api/v1/inbox", response_model=InboxResponse)
def get_inbox(
    email: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
    current_user: str = Depends(get_current_user),
):
    target = (email or current_user).lower()
    if target != current_user and not _is_admin(current_user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    records = load_all_for_user(target)
    return _build_response(records, target, channel)


@router.get("/api/v1/inbox/chat", response_model=InboxResponse)
def get_inbox_chat(
    email: Optional[str] = Query(None),
    current_user: str = Depends(get_current_user),
):
    target = (email or current_user).lower()
    if target != current_user and not _is_admin(current_user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    records = load_all_for_user(target)
    return _build_response(records, target, "chat")


@router.get("/api/v1/inbox/gmail", response_model=InboxResponse)
def get_inbox_gmail(
    email: Optional[str] = Query(None),
    current_user: str = Depends(get_current_user),
):
    target = (email or current_user).lower()
    if target != current_user and not _is_admin(current_user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    records = load_all_for_user(target)
    return _build_response(records, target, "gmail")


@router.get("/api/v1/admin/inbox/users")
def admin_list_users(admin: str = Depends(require_admin)):
    return {"success": True, "users": list_users()}


@router.get("/api/v1/admin/inbox", response_model=InboxResponse)
def admin_get_all(
    channel: Optional[str] = Query(None),
    admin: str = Depends(require_admin),
):
    records = load_all()
    resp = _build_response(records, "all", channel)
    resp.userEmail = "all"
    return resp


def _is_admin(email: str) -> bool:
    from app.config import settings
    return settings.is_admin(email)


@router.get("/api/v1/public/history")
def public_history():
    """Unauthenticated read of all raw chat + gmail history records, straight from S3.

    Returns {"records": [...]} (the same shape as the consolidated S3 files) for the
    ContextWeave demo UI. Intentionally has no auth.
    """
    records: list = []
    for channel in ("chat", "gmail"):
        data = get_object(history_channel_key(channel)) or {}
        records.extend(data.get("records", []))
    return {"records": records}
