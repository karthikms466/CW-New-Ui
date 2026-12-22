"""Load and cache questions.json from S3 with ETag-based refresh."""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional

from app.config import settings
from app.integrations.s3 import _client, get_object

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_questions: Optional[dict] = None
_etag: Optional[str] = None
_last_checked: float = 0.0


def _validate(data: dict) -> None:
    if not isinstance(data.get('chat'), list):
        raise ValueError("questions.json missing 'chat' array")
    if not isinstance(data.get('email'), list):
        raise ValueError("questions.json missing 'email' array")
    for item in data['chat']:
        if not item.get('id') or not item.get('match'):
            raise ValueError(f"Invalid chat scenario: {item.get('id')!r}")
    for item in data['email']:
        if not item.get('id') or not item.get('match'):
            raise ValueError(f"Invalid email scenario: {item.get('id')!r}")


def get_questions(force: bool = False) -> dict:
    """Return cached questions dict, refreshing when TTL expires."""
    global _questions, _etag, _last_checked

    with _lock:
        now = time.monotonic()
        if not force and _questions is not None:
            if now - _last_checked < settings.question_cache_ttl_seconds:
                return _questions

        # HEAD request to check ETag cheaply
        try:
            s3 = _client()
            head = s3.head_object(
                Bucket=settings.s3_bucket, Key=settings.questions_key
            )
            new_etag = head.get("ETag")
        except Exception:
            logger.exception("scenario_loader.head_failed")
            if _questions is not None:
                return _questions
            raise

        _last_checked = now
        if new_etag == _etag and _questions is not None:
            return _questions

        # ETag changed — fetch and validate
        try:
            resp = s3.get_object(
                Bucket=settings.s3_bucket, Key=settings.questions_key
            )
            import json
            data = json.loads(resp["Body"].read())
            _validate(data)
            _questions = data
            _etag = new_etag
            logger.info("scenario_loader.reloaded version=%s", data.get('version'))
        except Exception:
            logger.exception("scenario_loader.load_failed — retaining previous version")
            if _questions is not None:
                return _questions
            raise

        return _questions


def invalidate() -> None:
    global _questions, _etag, _last_checked
    with _lock:
        _questions = None
        _etag = None
        _last_checked = 0.0
