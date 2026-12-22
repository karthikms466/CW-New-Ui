"""Redis cache client — graceful no-op when REDIS_URL is unset."""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

_client = None
_init_done = False


def _get_client():
    global _client, _init_done
    if _init_done:
        return _client
    _init_done = True
    from app.config import settings
    if not settings.redis_url:
        return None
    try:
        import redis as redis_lib
        _client = redis_lib.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
            decode_responses=True,
        )
        _client.ping()
        logger.info("cache.redis_connected url=REDACTED")
    except Exception as exc:
        logger.warning("cache.redis_unavailable — running without cache: %s", exc)
        _client = None
    return _client


def get(key: str) -> Optional[Any]:
    c = _get_client()
    if c is None:
        return None
    try:
        raw = c.get(key)
        return json.loads(raw) if raw is not None else None
    except Exception:
        return None


def set(key: str, value: Any, ttl: int = 300) -> None:
    c = _get_client()
    if c is None:
        return
    try:
        c.setex(key, ttl, json.dumps(value))
    except Exception:
        pass


def delete(key: str) -> None:
    c = _get_client()
    if c is None:
        return
    try:
        c.delete(key)
    except Exception:
        pass
