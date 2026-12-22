"""Google OAuth2 credential management — loads from AWS Secrets Manager."""

from __future__ import annotations

import json
import logging
import threading
from typing import Optional

import boto3
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.config import settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_credentials: Optional[Credentials] = None


def _load_secret() -> dict:
    client = boto3.client("secretsmanager", region_name=settings.aws_region)
    resp = client.get_secret_value(SecretId=settings.google_secret_id)
    return json.loads(resp["SecretString"])


def get_credentials() -> Credentials:
    """Return a valid, auto-refreshed Credentials object for Jordan's account."""
    global _credentials
    with _lock:
        if _credentials is None:
            secret = _load_secret()
            _credentials = Credentials(
                token=None,
                refresh_token=secret["refresh_token"],
                token_uri=secret.get("token_uri", "https://oauth2.googleapis.com/token"),
                client_id=secret["client_id"],
                client_secret=secret["client_secret"],
                scopes=secret.get("scopes"),
            )
        if not _credentials.valid:
            try:
                _credentials.refresh(Request())
            except Exception:
                logger.exception("google_auth.refresh_failed — invalidating credentials")
                _credentials = None
                raise
        return _credentials


def invalidate() -> None:
    global _credentials
    with _lock:
        _credentials = None
