"""Verify Jordan's Google identity and scopes from stored credentials."""

from __future__ import annotations

import sys

from app.integrations.google_auth import get_credentials
from app.integrations.gmail import get_profile
from app.config import settings

import requests as http_requests


def main():
    print("Loading credentials from Secrets Manager...")
    creds = get_credentials()

    resp = http_requests.get(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=10,
    )
    resp.raise_for_status()
    info = resp.json()
    actual_email = info.get("email", "").lower()

    if actual_email != settings.assistant_email.lower():
        print(f"FAIL: authenticated as {actual_email!r}, expected {settings.assistant_email!r}")
        sys.exit(1)

    profile = get_profile()
    mailbox = profile.get("emailAddress", "").lower()
    if mailbox != settings.assistant_email.lower():
        print(f"FAIL: Gmail mailbox is {mailbox!r}, expected {settings.assistant_email!r}")
        sys.exit(1)

    print(f"OK: identity verified as {settings.assistant_email}")
    print(f"OK: Gmail mailbox confirmed")
    print(f"OK: scopes: {list(creds.scopes or [])}")


if __name__ == "__main__":
    main()
