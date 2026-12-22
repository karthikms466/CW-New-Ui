"""Shared Pydantic models for Jordan assistant."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class Channel(str, Enum):
    CHAT = "chat"
    GMAIL = "gmail"


class ProcessingStatus(str, Enum):
    RECEIVED = "RECEIVED"
    WAITING_FOR_SIGN_OFF = "WAITING_FOR_SIGN_OFF"
    WAITING_FOR_ATTACHMENT = "WAITING_FOR_ATTACHMENT"
    SENDING = "SENDING"
    SENT_PENDING_STORAGE = "SENT_PENDING_STORAGE"
    REPLIED = "REPLIED"
    SEND_UNCERTAIN = "SEND_UNCERTAIN"
    FAILED = "FAILED"


class HistoryRecord(BaseModel):
    """One conversation turn stored as a single S3 object."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    messageId: str
    userEmail: str
    channel: str
    sender: str
    assistant: str
    subject: Optional[str] = None
    question: str
    answer: Optional[str] = None
    replyText: Optional[str] = None
    timestamp: str = Field(default_factory=utcnow)
    receivedAt: Optional[str] = None
    status: str = ProcessingStatus.RECEIVED.value
    scenarioId: Optional[str] = None
    scenarioVersion: Optional[str] = None
    dataMode: str = "DEMO_FIXTURE"
    contextWeaveTag: str = "Unmatched"
    scenarioTemplate: Optional[Any] = None
    threadId: Optional[str] = None
    spaceName: Optional[str] = None
    attachments: list[str] = Field(default_factory=list)
    providerReplyId: Optional[str] = None
    # Internal reconciliation
    outgoingRequestId: Optional[str] = None
    # Context Weave reflection (all taken from the scenario JSON, placeholders rendered)
    matchMethod: Optional[str] = None          # exact | keyword | subject_and_keywords | fallback
    trace: Optional[dict] = None               # "How Jordan handled this", no secrets
    goal: Optional[dict] = None                # {"title", "status": waiting|finished, "routine"}
    creation: Optional[dict] = None            # {"title", "file", "status": draft|signed_off}
    needsYou: list[str] = Field(default_factory=list)   # e.g. ["Sign off"]
    needsSignOff: bool = False
    onArrival: Optional[str] = None
    onSignOff: Optional[str] = None
    approval: Optional[dict] = None            # {"by", "at", "source"} once signed off
    events: list[dict] = Field(default_factory=list)    # [{"at", "event"}] processing log


class ProcessingRecord(BaseModel):
    """Mutable state for one inbound message — stored separately from history."""

    messageHash: str
    channel: str
    provider_message_id: str
    status: str = ProcessingStatus.RECEIVED.value
    scenario_id: Optional[str] = None
    scenario_version: Optional[str] = None
    outgoing_request_id: Optional[str] = None
    send_attempt_at: Optional[str] = None
    provider_reply_id: Optional[str] = None
    history_record_id: Optional[str] = None
    created_at: str = Field(default_factory=utcnow)
    updated_at: str = Field(default_factory=utcnow)
    error: Optional[str] = None


class InboxConversation(BaseModel):
    """Frontend-facing conversation summary."""

    id: str
    messageId: str
    userEmail: str
    channel: str
    sender: str
    subject: Optional[str] = None
    question: str
    answer: Optional[str] = None
    replyText: Optional[str] = None
    timestamp: str
    receivedAt: Optional[str] = None
    status: str
    scenarioId: Optional[str] = None
    contextWeaveTag: str = "Unmatched"
    attachments: list[str] = Field(default_factory=list)


class InboxResponse(BaseModel):
    success: bool = True
    userEmail: str
    total: int
    chatCount: int
    gmailCount: int
    pendingCount: int
    updatedAt: str = Field(default_factory=utcnow)
    conversations: list[InboxConversation]
    nextCursor: Optional[str] = None


class ApprovalRequest(BaseModel):
    record_id: str
    scenario_version: str
    decision: str  # "approve"


class SignOffEvent(BaseModel):
    """Sign-off event sent by Context Weave to the integration bridge."""

    event_id: str
    scenario_id: str
    decision: str  # "approve"
    message_id: Optional[str] = None       # Gmail message id of the original email
    conversation_id: Optional[str] = None  # Context Weave / history record id
    approved_by: Optional[str] = None
