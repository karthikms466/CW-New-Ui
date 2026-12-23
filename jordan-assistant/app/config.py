"""Runtime configuration — loaded from environment / .env at startup."""

from __future__ import annotations

from functools import cached_property
from typing import FrozenSet

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        populate_by_name=True,
    )

    app_env: str = "nonprod"
    aws_region: str = "us-east-1"

    s3_bucket: str
    s3_prefix: str = "assistants/jordan/"
    questions_key: str = "assistants/jordan/config/program-manager/questions.json"
    attachments_prefix: str = "assistants/jordan/attachments/program-manager/"
    # Other tenants served by this same Jordan account (comma-separated). Their scenarios are merged
    # into the primary file above (ids prefixed with the folder name) and their attachments are searched too.
    extra_questions_keys: str = "assistants/jordan/config/gis/questions.json"
    extra_attachments_prefixes: str = "assistants/jordan/attachments/gis/"

    google_secret_id: str = "nonprod/jordan/google-oauth"

    assistant_email: str = "jordan.ellis-vls@vriodigital.com"
    assistant_display_name: str = "Jordan"
    workspace_domain: str = "vriodigital.com"

    # Maps ALLOWED_USERS / ADMIN_EMAILS env vars via alias
    allowed_users_raw: str = Field("", alias="ALLOWED_USERS", validation_alias="ALLOWED_USERS")
    admin_emails_raw: str = Field("", alias="ADMIN_EMAILS", validation_alias="ADMIN_EMAILS")

    poll_interval_seconds: int = 5
    # Seconds after the Chat message that the reply is sent (scenario reply.delay_seconds wins)
    default_chat_delay_seconds: float = 4.0
    # Look senders up in the Google Directory (People API); falls back to the email address
    directory_lookup_enabled: bool = True
    # Allow the Live Jordan inbox page's "Sign off" button (unauthenticated, like public history)
    public_signoff_enabled: bool = Field(False, alias="PUBLIC_SIGNOFF_ENABLED", validation_alias="PUBLIC_SIGNOFF_ENABLED")
    # HMAC-SHA256 secret shared with Context Weave for the sign-off webhook; empty disables it
    context_weave_webhook_secret: str = Field("", alias="CW_WEBHOOK_SECRET", validation_alias="CW_WEBHOOK_SECRET")
    question_cache_ttl_seconds: int = 10
    reply_enabled: bool = False

    redis_url: str = ""  # e.g. redis://host:6379/0 — empty disables caching

    inbox_allowed_origin: str = "https://inbox.vriodigital.ai"
    inbox_google_oidc_client_id: str = ""

    @cached_property
    def allowed_users(self) -> FrozenSet[str]:
        return frozenset(
            e.strip().lower()
            for e in self.allowed_users_raw.split(",")
            if e.strip()
        )

    @cached_property
    def admin_emails(self) -> FrozenSet[str]:
        return frozenset(
            e.strip().lower()
            for e in self.admin_emails_raw.split(",")
            if e.strip()
        )

    def is_allowed_user(self, email: str) -> bool:
        return email.lower() in self.allowed_users

    def is_admin(self, email: str) -> bool:
        return email.lower() in self.admin_emails


settings = Settings()
