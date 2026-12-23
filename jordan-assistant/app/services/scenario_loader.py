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


def _extra_keys() -> list[str]:
    return [k.strip() for k in settings.extra_questions_keys.split(",") if k.strip()]


def _tenant_tag(key: str) -> str:
    """'assistants/jordan/config/gis/questions.json' -> 'gis' (used to keep scenario ids unique)."""
    parts = key.split("/")
    return parts[-2] if len(parts) >= 2 else "x"


def _merge(primary: dict, extras: list[tuple[str, dict]]) -> dict:
    """Primary file wins for top-level fields; chat/email scenarios from every file are combined."""
    merged = dict(primary)
    merged["chat"] = list(primary.get("chat") or [])
    merged["email"] = list(primary.get("email") or [])
    for key, data in extras:
        tag = _tenant_tag(key)
        for kind in ("chat", "email"):
            for item in data.get(kind) or []:
                item = dict(item)
                item["id"] = f"{tag}-{item['id']}"
                merged[kind].append(item)
    return merged


def get_questions(force: bool = False) -> dict:
    """Return cached questions dict (primary file + any extra tenant files), refreshing when TTL expires."""
    global _questions, _etag, _last_checked
    import json

    with _lock:
        now = time.monotonic()
        if not force and _questions is not None:
            if now - _last_checked < settings.question_cache_ttl_seconds:
                return _questions

        keys = [settings.questions_key] + _extra_keys()
        # HEAD requests to check ETags cheaply
        try:
            s3 = _client()
            etags = []
            for i, key in enumerate(keys):
                try:
                    etags.append(s3.head_object(Bucket=settings.s3_bucket, Key=key).get("ETag"))
                except Exception:
                    if i == 0:
                        raise
                    logger.warning("scenario_loader.extra_missing key=%s", key)
                    etags.append(None)
            new_etag = "|".join(str(e) for e in etags)
        except Exception:
            logger.exception("scenario_loader.head_failed")
            if _questions is not None:
                return _questions
            raise

        _last_checked = now
        if new_etag == _etag and _questions is not None:
            return _questions

        # ETag changed: fetch and validate
        try:
            loaded = []
            for key, et in zip(keys, etags):
                if et is None:
                    continue
                data = json.loads(s3.get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read().decode("utf-8-sig"))
                _validate(data)
                loaded.append((key, data))
            _questions = _merge(loaded[0][1], loaded[1:])
            _etag = new_etag
            logger.info("scenario_loader.reloaded files=%d scenarios=%d",
                        len(loaded), len(_questions["chat"]) + len(_questions["email"]))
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
