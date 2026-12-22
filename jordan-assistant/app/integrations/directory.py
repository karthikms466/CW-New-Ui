"""Google Directory (People API) lookup for sender details.

Used to fill {first_name}, {sender_name} and {sender_title}. Any failure (scope not
granted, person not found, API error) returns None and the caller falls back to the
From header / email address, so a Directory problem can never stop a reply.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Optional

import googleapiclient.discovery
from googleapiclient.errors import HttpError

from app.config import settings
from app.integrations.google_auth import get_credentials

logger = logging.getLogger(__name__)

_SOURCES = ["DIRECTORY_SOURCE_TYPE_DOMAIN_PROFILE", "DIRECTORY_SOURCE_TYPE_DOMAIN_CONTACT"]
_CACHE_TTL = 3600          # a person's name/title rarely changes
_DISABLE_TTL = 600         # after a 403/API-disabled error, stop trying for a while

_lock = threading.Lock()
_cached_service: Any = None
_cache: dict[str, tuple[float, Optional[dict]]] = {}
_disabled_until: float = 0.0


def _service() -> Any:
    global _cached_service
    if _cached_service is None:
        _cached_service = googleapiclient.discovery.build(
            "people", "v1", credentials=get_credentials(), cache_discovery=False
        )
    return _cached_service


def _pick(people: list[dict], email: str) -> Optional[dict]:
    for person in people:
        addresses = [a.get("value", "").lower() for a in person.get("emailAddresses", [])]
        if email in addresses:
            names = person.get("names") or [{}]
            orgs = person.get("organizations") or [{}]
            return {
                "name": names[0].get("displayName", ""),
                "first_name": names[0].get("givenName", ""),
                "title": orgs[0].get("title", ""),
            }
    return None


def lookup(email: str) -> Optional[dict]:
    """Return {'name', 'first_name', 'title'} for the email, or None."""
    global _disabled_until
    email = (email or "").lower().strip()
    if not email or not settings.directory_lookup_enabled:
        return None

    now = time.monotonic()
    with _lock:
        hit = _cache.get(email)
        if hit and now - hit[0] < _CACHE_TTL:
            return hit[1]
        if now < _disabled_until:
            return None

    try:
        resp = _service().people().searchDirectoryPeople(
            query=email,
            readMask="names,emailAddresses,organizations",
            sources=_SOURCES,
            pageSize=10,
        ).execute()
        result = _pick(resp.get("people", []), email)
    except HttpError as exc:
        if exc.status_code in (401, 403):
            logger.warning("directory.unavailable status=%s (token missing directory scope?)", exc.status_code)
            with _lock:
                _disabled_until = time.monotonic() + _DISABLE_TTL
        else:
            logger.warning("directory.lookup_failed status=%s", exc.status_code)
        return None
    except Exception:
        logger.exception("directory.lookup_error")
        return None

    with _lock:
        _cache[email] = (now, result)
    return result
