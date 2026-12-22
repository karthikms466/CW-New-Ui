"""Fetch approved DOCX attachments from S3."""

from __future__ import annotations

import os

from app.config import settings
from app.integrations.s3 import get_bytes, object_exists


def _validate(filename: str) -> None:
    # Only .docx, no path separators
    if not filename.endswith(".docx") or os.sep in filename or "/" in filename or "\\" in filename:
        raise ValueError(f"Invalid attachment name: {filename!r}")


def exists(filename: str) -> bool:
    """True if the approved .docx is present in S3 (checked without downloading it)."""
    _validate(filename)
    return object_exists(f"{settings.attachments_prefix}{filename}")


def get_attachment_bytes(filename: str) -> bytes:
    """Return raw bytes for an approved .docx fixture.

    Raises ValueError for invalid names; raises RuntimeError if missing.
    """
    _validate(filename)

    key = f"{settings.attachments_prefix}{filename}"
    data = get_bytes(key)
    if data is None:
        raise RuntimeError(f"Required attachment missing in S3: {filename!r}")
    return data
