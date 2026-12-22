"""Per-message processing state machine backed by S3 conditional writes."""

from __future__ import annotations

import logging
import uuid
from typing import Optional

from app.integrations.s3 import (
    get_object,
    get_object_with_etag,
    processing_key,
    put_conditional,
    put_new,
    put_unconditional,
)
from app.models import ProcessingRecord, ProcessingStatus, utcnow

logger = logging.getLogger(__name__)


def claim(channel: str, provider_msg_id: str) -> Optional[ProcessingRecord]:
    """Atomic create-if-absent claim. Returns the record on success, None if duplicate."""
    key = processing_key(channel, provider_msg_id)
    record = ProcessingRecord(
        messageHash=key.split("/")[-1].replace(".json", ""),
        channel=channel,
        provider_message_id=provider_msg_id,
        status=ProcessingStatus.RECEIVED.value,
        outgoing_request_id=str(uuid.uuid4()),
    )
    created = put_new(key, record.model_dump())
    if not created:
        existing = get_object(key)
        if existing:
            return ProcessingRecord(**existing)
        return None
    return record


def load(channel: str, provider_msg_id: str) -> Optional[ProcessingRecord]:
    key = processing_key(channel, provider_msg_id)
    raw = get_object(key)
    return ProcessingRecord(**raw) if raw else None


def _update(channel: str, provider_msg_id: str, **fields) -> None:
    key = processing_key(channel, provider_msg_id)
    existing = get_object(key) or {}
    existing.update({"updated_at": utcnow(), **fields})
    put_unconditional(key, existing)


def mark_waiting_sign_off(channel: str, provider_msg_id: str, scenario_id: str, scenario_version: str) -> None:
    _update(channel, provider_msg_id,
            status=ProcessingStatus.WAITING_FOR_SIGN_OFF.value,
            scenario_id=scenario_id, scenario_version=scenario_version)


def mark_waiting_attachment(channel: str, provider_msg_id: str) -> None:
    _update(channel, provider_msg_id, status=ProcessingStatus.WAITING_FOR_ATTACHMENT.value)


def mark_sending(channel: str, provider_msg_id: str) -> bool:
    """Transition to SENDING with ETag guard. Returns True on success."""
    key = processing_key(channel, provider_msg_id)
    existing, etag = get_object_with_etag(key)
    if existing is None or etag is None:
        return False
    existing.update({"status": ProcessingStatus.SENDING.value, "send_attempt_at": utcnow()})
    return put_conditional(key, existing, etag)


def mark_sent_pending_storage(channel: str, provider_msg_id: str, provider_reply_id: str) -> None:
    _update(channel, provider_msg_id,
            status=ProcessingStatus.SENT_PENDING_STORAGE.value,
            provider_reply_id=provider_reply_id)


def mark_replied(channel: str, provider_msg_id: str, history_record_id: str) -> None:
    _update(channel, provider_msg_id,
            status=ProcessingStatus.REPLIED.value,
            history_record_id=history_record_id)


def mark_send_uncertain(channel: str, provider_msg_id: str, error: str) -> None:
    _update(channel, provider_msg_id,
            status=ProcessingStatus.SEND_UNCERTAIN.value,
            error=error)


def mark_failed(channel: str, provider_msg_id: str, error: str) -> None:
    _update(channel, provider_msg_id,
            status=ProcessingStatus.FAILED.value,
            error=error)
