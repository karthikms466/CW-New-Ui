"""Save and load history records — consolidated into one JSON per channel.

Storage layout:
  assistants/jordan/history/chat.json   → {"records": [...]}
  assistants/jordan/history/email.json  → {"records": [...]}

Writes use ETag-based optimistic locking via update_conditional().
"""

from __future__ import annotations

import logging

from app.integrations.s3 import (
    get_object,
    history_channel_key,
    update_conditional,
)
from app.models import HistoryRecord, utcnow

logger = logging.getLogger(__name__)

_CHANNELS = ("chat", "gmail")


def save_record(record: HistoryRecord) -> bool:
    """Append record to the channel file. Returns True if newly created."""
    key = history_channel_key(record.channel)
    was_new: list[bool] = [True]

    def updater(existing: dict | None) -> dict:
        data = existing or {"records": []}
        records: list = data.get("records", [])
        for i, r in enumerate(records):
            if r.get("id") == record.id:
                was_new[0] = False
                return data  # already exists — don't overwrite
        was_new[0] = True
        records.append(record.model_dump())
        return {"records": records}

    update_conditional(key, updater)
    return was_new[0]


def update_record(record: HistoryRecord) -> None:
    """Update an existing record in-place (find by id, replace)."""
    record.timestamp = utcnow()
    key = history_channel_key(record.channel)

    def updater(existing: dict | None) -> dict:
        data = existing or {"records": []}
        records: list = data.get("records", [])
        for i, r in enumerate(records):
            if r.get("id") == record.id:
                records[i] = record.model_dump()
                return {"records": records}
        # Not found — append
        records.append(record.model_dump())
        return {"records": records}

    update_conditional(key, updater)


def find_by_message(channel: str, message_id: str) -> HistoryRecord | None:
    """Return the stored record for one provider message id, or None."""
    data = get_object(history_channel_key(channel)) or {}
    for raw in data.get("records", []):
        if raw.get("messageId") == message_id:
            try:
                return HistoryRecord(**raw)
            except Exception:
                logger.warning("history.invalid_record channel=%s", channel)
    return None


def find_by_id(channel: str, record_id: str) -> HistoryRecord | None:
    data = get_object(history_channel_key(channel)) or {}
    for raw in data.get("records", []):
        if raw.get("id") == record_id:
            try:
                return HistoryRecord(**raw)
            except Exception:
                logger.warning("history.invalid_record channel=%s", channel)
    return None


def upsert_by_message(record: HistoryRecord) -> bool:
    """Save the record, replacing any existing one for the same provider message.

    One conversation per message: a Gmail thread that first sat waiting for sign-off
    is updated in place when the reply is sent, never duplicated. The existing record
    id is kept so links to the conversation stay valid. Returns True if newly created.
    """
    key = history_channel_key(record.channel)
    was_new: list[bool] = [True]

    def updater(existing: dict | None) -> dict:
        data = existing or {"records": []}
        records: list = data.get("records", [])
        matches = [r for r in records if r.get("messageId") == record.messageId]
        if not matches:
            was_new[0] = True
            records.append(record.model_dump())
            return {"records": records}
        # Keep the first record's id and position; drop any older duplicates of the
        # same message (earlier versions saved a new waiting record on every pass).
        record.id = matches[0].get("id", record.id)
        was_new[0] = False
        merged: list = []
        replaced = False
        for r in records:
            if r.get("messageId") != record.messageId:
                merged.append(r)
            elif not replaced:
                merged.append(record.model_dump())
                replaced = True
        return {"records": merged}

    update_conditional(key, updater)
    return was_new[0]


def load_all_for_user(user_email: str) -> list[HistoryRecord]:
    target = user_email.lower()
    records: list[HistoryRecord] = []
    for channel in _CHANNELS:
        data = get_object(history_channel_key(channel))
        if not data:
            continue
        for raw in data.get("records", []):
            if raw.get("userEmail", "").lower() != target:
                continue
            try:
                records.append(HistoryRecord(**raw))
            except Exception:
                logger.warning("history.invalid_record channel=%s", channel)
    return records


def load_all() -> list[HistoryRecord]:
    records: list[HistoryRecord] = []
    for channel in _CHANNELS:
        data = get_object(history_channel_key(channel))
        if not data:
            continue
        for raw in data.get("records", []):
            try:
                records.append(HistoryRecord(**raw))
            except Exception:
                logger.warning("history.invalid_record channel=%s", channel)
    return records


def list_users() -> list[str]:
    """Return distinct user emails that have history records."""
    emails: set[str] = set()
    for channel in _CHANNELS:
        data = get_object(history_channel_key(channel))
        if not data:
            continue
        for raw in data.get("records", []):
            email = raw.get("userEmail", "")
            if email:
                emails.add(email.lower())
    return sorted(emails)
