"""Background polling worker — two independent loops (Chat + Gmail).

Run as:  python -m app.worker
"""

from __future__ import annotations

import logging
import signal
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.config import settings
from app.integrations import chat as chat_api
from app.integrations import gmail as gmail_api
from app.integrations.google_auth import get_credentials
from app.integrations.s3 import (
    activation_key,
    chat_cursor_key,
    delete_object,
    get_object,
    gmail_cursor_key,
    put_new,
    put_unconditional,
    worker_lock_key,
)
from app.models import ProcessingStatus
from app.services import approvals as approval_svc
from app.services import processing_state as ps
from app.services.processor import process_chat_message, process_gmail_message
from app.services.scenario_loader import get_questions

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("worker")

_running = True


def _handle_sigterm(signum, frame):
    global _running
    logger.info("worker.sigterm — shutting down gracefully")
    _running = False


signal.signal(signal.SIGTERM, _handle_sigterm)
signal.signal(signal.SIGINT, _handle_sigterm)


# ---------------------------------------------------------------------------
# Singleton S3 lock
# ---------------------------------------------------------------------------

_LOCK_ID = str(uuid.uuid4())


def _acquire_lock() -> bool:
    key = worker_lock_key()
    return put_new(key, {"worker_id": _LOCK_ID, "started_at": _now()})


def _release_lock() -> None:
    delete_object(worker_lock_key())


# ---------------------------------------------------------------------------
# Activation
# ---------------------------------------------------------------------------

def _get_activation_time() -> Optional[str]:
    act = get_object(activation_key())
    return act.get("activated_at") if act else None


def _set_activation_time() -> str:
    now = _now()
    put_unconditional(activation_key(), {"activated_at": now})
    return now


# ---------------------------------------------------------------------------
# Chat polling loop
# ---------------------------------------------------------------------------

def _poll_chat(activation_time: str) -> None:
    """Poll all DMs for each allowed user."""
    allowed = settings.allowed_users
    for user_email in allowed:
        try:
            _poll_chat_for_user(user_email, activation_time)
        except Exception:
            logger.exception("chat_loop.user_error user=REDACTED")


_local_space_cache: dict[str, Optional[str]] = {}
_local_resource_cache: dict[str, Optional[str]] = {}

_SPACE_TTL = 86400    # 24 h — DM spaces don't change
_RESOURCE_TTL = 86400


def _poll_chat_for_user(user_email: str, activation_time: str) -> None:
    from app.integrations import cache as rcache

    # Cache space name — DMs don't change, no need to look up every cycle
    space_key = f"jordan:space:{user_email}"
    space_name = _local_space_cache.get(user_email) or rcache.get(space_key)
    if space_name is None:
        space_name = chat_api.find_direct_message(user_email)
        if space_name:
            rcache.set(space_key, space_name, ttl=_SPACE_TTL)
        _local_space_cache[user_email] = space_name
    if space_name is None:
        return

    # Resolve the user's Chat resource name once per space so we can skip
    # Jordan's own replies (which also appear as HUMAN type in the DM).
    resource_key = f"jordan:resource:{space_name}"
    user_resource = _local_resource_cache.get(space_name) or rcache.get(resource_key)
    if user_resource is None:
        user_resource = chat_api.get_member_resource_name(space_name, user_email)
        if user_resource:
            rcache.set(resource_key, user_resource, ttl=_RESOURCE_TTL)
        _local_resource_cache[space_name] = user_resource

    cursor_key = chat_cursor_key(space_name)
    state = get_object(cursor_key) or {}
    high_water: str = state.get("high_water_time", activation_time)
    seen_ids: set = set(state.get("seen_ids", []))

    messages = chat_api.list_messages_since(space_name, high_water)
    new_high_water = high_water
    new_seen: list[str] = []

    for msg in messages:
        msg_name = msg.get("name", "")
        if msg_name in seen_ids:
            continue

        sender = msg.get("sender", {})
        if sender.get("type") == "BOT":
            new_seen.append(msg_name)
            continue

        # Skip messages not from the expected user (e.g. Jordan's own replies).
        # If we couldn't resolve the resource name, fall back to processing all.
        if user_resource and sender.get("name") != user_resource:
            new_seen.append(msg_name)
            continue

        display_name = sender.get("displayName", "")
        process_chat_message(space_name, msg, user_email, display_name)

        create_time = msg.get("createTime", "")
        if create_time > new_high_water:
            new_high_water = create_time
        new_seen.append(msg_name)

    all_seen = list(seen_ids) + new_seen
    put_unconditional(cursor_key, {
        "high_water_time": new_high_water,
        "last_poll_at": _now(),
        "seen_ids": all_seen[-500:],
    })


# ---------------------------------------------------------------------------
# Gmail polling loop
# ---------------------------------------------------------------------------

_done_gmail_ids: set[str] = set()   # warm-container memo: messages with nothing left to do


def _gmail_needs_fetch(msg_id: str) -> bool:
    """Cheap check (state in S3) so a pass does not re-download every old email."""
    if msg_id in _done_gmail_ids:
        return False
    state = ps.load("gmail", msg_id)
    if state is None:
        return True  # new message
    if state.status in (ProcessingStatus.REPLIED.value, ProcessingStatus.FAILED.value):
        _done_gmail_ids.add(msg_id)
        return False
    if state.status == ProcessingStatus.WAITING_FOR_SIGN_OFF.value:
        # Only worth reading again once a valid sign-off exists.
        return approval_svc.get_valid(msg_id, state.scenario_id) is not None
    return True


def _poll_gmail(activation_time: str) -> None:
    activation_ms = int(
        datetime.fromisoformat(activation_time.replace("Z", "+00:00")).timestamp() * 1000
    )

    allowed = settings.allowed_users
    for user_email in allowed:
        try:
            messages = gmail_api.list_messages(
                user_email, settings.assistant_email, activation_ms,
                should_fetch=_gmail_needs_fetch,
            )
            for msg in messages:
                # Skip messages from Jordan itself or aliases
                if msg.sender_email == settings.assistant_email.lower():
                    continue
                if msg.internal_date_ms < activation_ms:
                    continue
                try:
                    process_gmail_message(msg)
                except Exception:
                    logger.exception("gmail_loop.message_error id=REDACTED")
        except Exception:
            logger.exception("gmail_loop.user_error user=REDACTED")


# ---------------------------------------------------------------------------
# WAITING_FOR_SIGN_OFF retry
# ---------------------------------------------------------------------------

def _retry_pending_sign_offs() -> None:
    """Kept for the Lambda entry point; sign-offs are applied by _poll_gmail.

    _gmail_needs_fetch re-reads a waiting email as soon as a valid approval exists for
    it, and process_gmail_message then sends the reply and updates the existing
    conversation. The old history scan here never matched the consolidated history
    files, so it did no work and only cost S3 reads every cycle.
    """
    return None


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def run() -> None:
    logger.info("worker.starting lock_id=%s", _LOCK_ID)

    if not _acquire_lock():
        logger.error("worker.lock_exists — another worker is running; exiting")
        sys.exit(1)

    try:
        # Verify identity
        creds = get_credentials()
        profile = gmail_api.get_profile()
        mailbox = profile.get("emailAddress", "").lower()
        if mailbox != settings.assistant_email.lower():
            raise RuntimeError(
                f"Wrong mailbox: expected {settings.assistant_email}, got {mailbox}"
            )
        logger.info("worker.identity_verified email=REDACTED")

        # Load questions on startup
        get_questions(force=True)

        activation_time = _get_activation_time() or _set_activation_time()
        logger.info("worker.activation_time time=%s", activation_time)

        while _running:
            cycle_start = time.monotonic()
            try:
                _poll_chat(activation_time)
            except Exception:
                logger.exception("worker.chat_poll_error")
            try:
                _poll_gmail(activation_time)
            except Exception:
                logger.exception("worker.gmail_poll_error")
            try:
                _retry_pending_sign_offs()
            except Exception:
                logger.exception("worker.sign_off_retry_error")

            elapsed = time.monotonic() - cycle_start
            sleep_for = max(0.0, settings.poll_interval_seconds - elapsed)
            if sleep_for > 0 and _running:
                time.sleep(sleep_for)

    finally:
        _release_lock()
        logger.info("worker.stopped")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


if __name__ == "__main__":
    run()
