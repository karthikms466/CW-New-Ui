"""S3 storage with safe key derivation and conditional writes."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

from app.config import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Key builders — no untrusted string is interpolated directly
# ---------------------------------------------------------------------------

def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def history_key(user_email: str, channel: str, record_id: str) -> str:
    safe_email = user_email.lower().strip()
    return f"{settings.s3_prefix}history/{safe_email}/{channel}/{record_id}.json"


def history_channel_key(channel: str) -> str:
    """Single consolidated JSON per channel: history/chat.json or history/email.json."""
    ch = "gmail" if channel == "gmail" else "chat"
    return f"{settings.s3_prefix}history/{ch}.json"


def processing_key(channel: str, provider_msg_id: str) -> str:
    return f"{settings.s3_prefix}state/processing/{channel}/{_hash(provider_msg_id)}.json"


def chat_cursor_key(space_name: str) -> str:
    return f"{settings.s3_prefix}state/chat/{_hash(space_name)}.json"


def gmail_cursor_key() -> str:
    return f"{settings.s3_prefix}state/gmail/cursor.json"


def approval_key(provider_msg_id: str) -> str:
    return f"{settings.s3_prefix}approvals/{_hash(provider_msg_id)}.json"


def webhook_event_key(event_id: str) -> str:
    return f"{settings.s3_prefix}state/webhook-events/{_hash(event_id)}.json"


def worker_lock_key() -> str:
    return f"{settings.s3_prefix}state/worker-lock.json"


def activation_key() -> str:
    return f"{settings.s3_prefix}state/activation.json"


# ---------------------------------------------------------------------------
# Low-level S3 helpers
# ---------------------------------------------------------------------------

def _client() -> Any:
    return boto3.client("s3", region_name=settings.aws_region)


def put_new(key: str, body: dict[str, Any]) -> bool:
    """Write a new S3 object only if it does not already exist (IfNoneMatch="*").

    Returns True on success, False if object already existed (conflict).
    """
    try:
        _client().put_object(
            Bucket=settings.s3_bucket,
            Key=key,
            Body=json.dumps(body, default=str).encode(),
            ContentType="application/json",
            IfNoneMatch="*",
        )
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] in (
            "ConditionalCheckFailedException", "PreconditionFailed"
        ):
            return False
        raise


def object_exists(key: str) -> bool:
    """True if the S3 object exists (HEAD request; nothing is downloaded)."""
    try:
        _client().head_object(Bucket=settings.s3_bucket, Key=key)
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def get_object(key: str) -> Optional[dict[str, Any]]:
    try:
        resp = _client().get_object(Bucket=settings.s3_bucket, Key=key)
        return json.loads(resp["Body"].read())
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchKey":
            return None
        raise


def get_object_with_etag(key: str) -> Tuple[Optional[dict[str, Any]], Optional[str]]:
    try:
        resp = _client().get_object(Bucket=settings.s3_bucket, Key=key)
        return json.loads(resp["Body"].read()), resp["ETag"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchKey":
            return None, None
        raise


def get_bytes(key: str) -> Optional[bytes]:
    try:
        resp = _client().get_object(Bucket=settings.s3_bucket, Key=key)
        return resp["Body"].read()
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchKey":
            return None
        raise


def put_conditional(key: str, body: dict[str, Any], etag: str) -> bool:
    """Update only if ETag matches (optimistic lock)."""
    try:
        _client().put_object(
            Bucket=settings.s3_bucket,
            Key=key,
            Body=json.dumps(body, default=str).encode(),
            ContentType="application/json",
            IfMatch=etag,
        )
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] in (
            "ConditionalCheckFailedException", "PreconditionFailed"
        ):
            return False
        raise


def put_unconditional(key: str, body: dict[str, Any]) -> None:
    _client().put_object(
        Bucket=settings.s3_bucket,
        Key=key,
        Body=json.dumps(body, default=str).encode(),
        ContentType="application/json",
    )


def delete_object(key: str) -> None:
    """Delete an S3 object (no-op if it doesn't exist)."""
    try:
        _client().delete_object(Bucket=settings.s3_bucket, Key=key)
    except ClientError:
        pass


def list_prefix(prefix: str) -> list[str]:
    """Return all object keys under prefix (paginated)."""
    s3 = _client()
    keys: list[str] = []
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=settings.s3_bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            keys.append(obj["Key"])
    return keys


MAX_RETRIES = 5


def update_conditional(key: str, updater: Any) -> bool:
    """Read-modify-write with ETag concurrency control. Returns True on success."""
    for attempt in range(MAX_RETRIES):
        existing, etag = get_object_with_etag(key)
        updated = updater(existing or {})
        if etag is None:
            if put_new(key, updated):
                return True
        else:
            if put_conditional(key, updated, etag):
                return True
        logger.warning("s3.conditional_conflict key=%s attempt=%d", key, attempt)
    logger.error("s3.conditional_failed key=%s", key)
    return False
