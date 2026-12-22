"""FastAPI dependency for Google OIDC-based authentication."""

from __future__ import annotations

import logging

from fastapi import Header, HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.config import settings

logger = logging.getLogger(__name__)


def _verify_google_token(token: str) -> dict:
    try:
        return id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            settings.inbox_google_oidc_client_id,
        )
    except Exception as exc:
        logger.warning("security.token_invalid: %s", type(exc).__name__)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")


def get_current_user(authorization: str = Header(...)) -> str:
    """Extract and verify Google OIDC Bearer token; return verified email."""
    if not authorization.startswith("Bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bearer token required")
    token = authorization[7:]
    info = _verify_google_token(token)

    if not info.get("email_verified"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Email not verified")
    hd = info.get("hd", "")
    if hd != settings.workspace_domain:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a workspace account")

    return info["email"].lower()


def require_admin(authorization: str = Header(...)) -> str:
    email = get_current_user(authorization)
    if not settings.is_admin(email):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return email
