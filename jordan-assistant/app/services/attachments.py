"""Fetch approved DOCX attachments from S3."""

from __future__ import annotations

import os

from app.config import settings
from app.integrations.s3 import get_bytes, object_exists


def _validate(filename: str) -> None:
    # Only .docx, no path separators
    if not filename.endswith(".docx") or os.sep in filename or "/" in filename or "\\" in filename:
        raise ValueError(f"Invalid attachment name: {filename!r}")


def _prefixes() -> list[str]:
    extra = [p.strip() for p in settings.extra_attachments_prefixes.split(",") if p.strip()]
    return [settings.attachments_prefix] + extra


def exists(filename: str) -> bool:
    """True if the approved .docx is present in S3 (checked without downloading it)."""
    _validate(filename)
    return any(object_exists(f"{p}{filename}") for p in _prefixes())


def get_attachment_bytes(filename: str) -> bytes:
    """Return raw bytes for an approved .docx fixture.

    Raises ValueError for invalid names; raises RuntimeError if missing.
    """
    _validate(filename)

    data = None
    for prefix in _prefixes():
        data = get_bytes(f"{prefix}{filename}")
        if data is not None:
            break
    if data is None:
        raise RuntimeError(f"Required attachment missing in S3: {filename!r}")
    return data
