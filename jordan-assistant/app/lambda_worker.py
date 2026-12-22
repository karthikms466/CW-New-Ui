"""Lambda entry-point for the worker.

EventBridge Scheduler fires this every minute.
Internally polls for ~55 seconds then exits, so each invocation
hands off cleanly to the next one.

Chat is polled on the main thread every poll interval. Gmail (a slow pass that
re-reads every inbox message) and the sign-off retry run on a background
thread, so a long Gmail pass never delays a Chat reply.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Total time budget for one invocation, counted from the moment the handler starts
# (so slow cold-start imports come out of it). Scheduler fires every 60s; finishing
# inside that keeps the next tick from hitting the lock and being skipped.
_MAX_RUN_SECONDS = 52
_MIN_POLL_SECONDS = 8
# If a Gmail pass is still running at the deadline, keep polling Chat while it
# finishes, but never for longer than this.
_MAX_OVERRUN_SECONDS = 120


def _run_cycles(
    poll_chat: Callable[[], None],
    poll_gmail_pass: Callable[[], None],
    poll_interval: float,
    max_run: float = _MAX_RUN_SECONDS,
    max_overrun: float = _MAX_OVERRUN_SECONDS,
) -> dict:
    """Poll Chat on this thread and Gmail on a background thread until the deadline.

    The Gmail thread always completes at least one pass, starts a further pass
    only if it should finish before the deadline, and is always joined before
    returning, so nothing is left running after the Lambda hands off.
    """
    start = time.monotonic()
    deadline = start + max_run
    stop = threading.Event()
    gmail = {"passes": 0, "last_duration": 0.0}

    def gmail_loop() -> None:
        while not stop.is_set():
            if gmail["passes"] > 0 and deadline - time.monotonic() < gmail["last_duration"] + 3:
                break
            began = time.monotonic()
            try:
                poll_gmail_pass()
            except Exception:
                logger.exception("worker.gmail_pass_error")
            gmail["last_duration"] = time.monotonic() - began
            gmail["passes"] += 1
            stop.wait(max(0.0, min(poll_interval, deadline - time.monotonic())))

    gmail_thread = threading.Thread(target=gmail_loop, name="gmail-loop", daemon=True)
    gmail_thread.start()

    chat_cycles = 0
    while True:
        now = time.monotonic()
        if now >= deadline and not gmail_thread.is_alive():
            break
        if now >= deadline + max_overrun:
            logger.warning("worker.gmail_overrun_cap_reached")
            break
        cycle_start = now
        try:
            poll_chat()
        except Exception:
            logger.exception("worker.chat_poll_error")
        chat_cycles += 1
        sleep_for = max(0.0, poll_interval - (time.monotonic() - cycle_start))
        if sleep_for > 0:
            time.sleep(sleep_for)

    stop.set()
    gmail_thread.join(timeout=30)
    if gmail_thread.is_alive():
        logger.warning("worker.gmail_thread_still_running")
    return {"cycles": chat_cycles, "gmail_passes": gmail["passes"]}


def handler(event, context):
    handler_start = time.monotonic()
    # Import here so cold-start errors surface as Lambda errors
    from app.config import settings
    from app.integrations import gmail as gmail_api
    from app.integrations.google_auth import get_credentials
    from app.services.scenario_loader import get_questions
    from app.worker import (
        _acquire_lock,
        _get_activation_time,
        _poll_chat,
        _poll_gmail,
        _release_lock,
        _retry_pending_sign_offs,
        _set_activation_time,
    )

    # Singleton lock — exit if another invocation is already running
    if not _acquire_lock():
        logger.info("worker.lambda_lock_busy — skipping this invocation")
        return {"status": "skipped", "reason": "lock_busy"}

    try:
        # Verify identity
        get_credentials()
        profile = gmail_api.get_profile()
        mailbox = profile.get("emailAddress", "").lower()
        if mailbox != settings.assistant_email.lower():
            raise RuntimeError(f"Wrong mailbox: expected {settings.assistant_email}, got {mailbox}")
        logger.info("worker.lambda_identity_verified")

        get_questions(force=True)
        activation_time = _get_activation_time() or _set_activation_time()

        def gmail_pass() -> None:
            try:
                _poll_gmail(activation_time)
            except Exception:
                logger.exception("worker.gmail_poll_error")
            try:
                _retry_pending_sign_offs()
            except Exception:
                logger.exception("worker.sign_off_retry_error")

        run_budget = max(_MIN_POLL_SECONDS, _MAX_RUN_SECONDS - (time.monotonic() - handler_start))
        result = _run_cycles(
            lambda: _poll_chat(activation_time),
            gmail_pass,
            settings.poll_interval_seconds,
            max_run=run_budget,
        )

        logger.info(
            "worker.lambda_done cycles=%d gmail_passes=%d",
            result["cycles"], result["gmail_passes"],
        )
        return {"status": "ok", **result}

    finally:
        _release_lock()
