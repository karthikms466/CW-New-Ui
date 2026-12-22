"""One-time Google OAuth2 consent for Jordan's account.

Run on a trusted workstation:
  python scripts/authorize_google.py

Saves client_id, client_secret, refresh_token and scopes to AWS Secrets Manager.
Never prints tokens.
"""

from __future__ import annotations

import json
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import boto3
from google_auth_oauthlib.flow import Flow
import requests as http_requests

# Allow Google to return a superset of requested scopes (happens when the account
# already has broader grants from a previous authorization).
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/chat.spaces.readonly",
    "https://www.googleapis.com/auth/chat.memberships.readonly",
    "https://www.googleapis.com/auth/chat.messages",
]

REDIRECT_URI = "http://localhost:8085"
EXPECTED_EMAIL = os.environ.get("ASSISTANT_EMAIL", "jordan.ellis-vls@vriodigital.com")
SECRET_ID = os.environ.get("GOOGLE_SECRET_ID", "nonprod/jordan/google-oauth")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
CLIENT_SECRETS_FILE = os.environ.get("GOOGLE_CLIENT_SECRETS", "client_secrets.json")

_received_code: list[str] = []


class _OAuthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        params = parse_qs(urlparse(self.path).query)
        code = params.get("code", [None])[0]
        if code:
            _received_code.append(code)
            body = b"<html><body><h2>Authorization complete.</h2><p>You can close this tab.</p></body></html>"
            self.send_response(200)
        else:
            error = params.get("error", ["unknown"])[0]
            body = f"<html><body><h2>Authorization failed: {error}</h2></body></html>".encode()
            self.send_response(400)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # suppress server request logs


def main():
    if not os.path.exists(CLIENT_SECRETS_FILE):
        print(f"ERROR: {CLIENT_SECRETS_FILE} not found.")
        print("Download it from Google Cloud Console → OAuth 2.0 Client IDs.")
        sys.exit(1)

    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI,
    )

    auth_url, _ = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )

    print(f"Opening browser for Google sign-in as {EXPECTED_EMAIL} ...")
    print("If the browser does not open, visit this URL manually:")
    print(f"  {auth_url}\n")
    webbrowser.open(auth_url)

    server = HTTPServer(("localhost", 8085), _OAuthHandler)
    print(f"Waiting for OAuth callback on {REDIRECT_URI} ...")
    server.handle_request()
    server.server_close()

    if not _received_code:
        print("ERROR: No authorization code received.")
        sys.exit(1)

    flow.fetch_token(code=_received_code[0])
    creds = flow.credentials

    if not creds.refresh_token:
        print("ERROR: No refresh token returned. Revoke existing tokens and retry.")
        sys.exit(1)

    # Verify identity
    resp = http_requests.get(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=10,
    )
    resp.raise_for_status()
    info = resp.json()
    actual_email = info.get("email", "").lower()

    if actual_email != EXPECTED_EMAIL.lower():
        print(f"ERROR: Authenticated as {actual_email!r}, expected {EXPECTED_EMAIL!r}")
        sys.exit(1)

    if not info.get("email_verified"):
        print("ERROR: email_verified is false")
        sys.exit(1)

    print(f"Identity verified: {actual_email}")
    print(f"Scopes granted: {len(creds.scopes or [])} scopes")

    secret_value = json.dumps({
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "refresh_token": creds.refresh_token,
        "token_uri": "https://oauth2.googleapis.com/token",
        "scopes": list(creds.scopes or SCOPES),
    })

    client = boto3.client("secretsmanager", region_name=AWS_REGION)
    try:
        client.create_secret(Name=SECRET_ID, SecretString=secret_value)
        print(f"Secret created: {SECRET_ID}")
    except client.exceptions.ResourceExistsException:
        client.update_secret(SecretId=SECRET_ID, SecretString=secret_value)
        print(f"Secret updated: {SECRET_ID}")

    print("Done. Tokens stored in Secrets Manager — not printed here.")


if __name__ == "__main__":
    main()
