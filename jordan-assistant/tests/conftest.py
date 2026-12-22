"""Shared test setup: settings env, the real scenario JSON, an in-memory S3."""

from __future__ import annotations

import copy
import json
import os
import sys
import types

import pytest

os.environ["S3_BUCKET"] = "test-bucket"
os.environ["ALLOWED_USERS"] = "nishant.srivastav@vriodigital.com,tester@vriodigital.com"
os.environ["ADMIN_EMAILS"] = "nishant.srivastav@vriodigital.com"
os.environ["REPLY_ENABLED"] = "true"
os.environ["CW_WEBHOOK_SECRET"] = "test-secret"
os.environ["DIRECTORY_LOOKUP_ENABLED"] = "false"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture(scope="session")
def questions() -> dict:
    with open(os.path.join(FIXTURES, "questions.json"), encoding="utf-8") as f:
        return json.load(f)


class FakeS3:
    """Just enough of app.integrations.s3 for the services under test."""

    def __init__(self):
        self.objects: dict[str, dict] = {}
        self.blobs: dict[str, bytes] = {}
        self._etag = 0

    def _next(self) -> str:
        self._etag += 1
        return f'"{self._etag}"'

    # --- JSON objects ---
    def put_new(self, key, body):
        if key in self.objects:
            return False
        self.objects[key] = {"body": copy.deepcopy(body), "etag": self._next()}
        return True

    def get_object(self, key):
        o = self.objects.get(key)
        return copy.deepcopy(o["body"]) if o else None

    def get_object_with_etag(self, key):
        o = self.objects.get(key)
        return (copy.deepcopy(o["body"]), o["etag"]) if o else (None, None)

    def put_conditional(self, key, body, etag):
        o = self.objects.get(key)
        if not o or o["etag"] != etag:
            return False
        self.objects[key] = {"body": copy.deepcopy(body), "etag": self._next()}
        return True

    def put_unconditional(self, key, body):
        self.objects[key] = {"body": copy.deepcopy(body), "etag": self._next()}

    def update_conditional(self, key, updater):
        existing = self.get_object(key)
        self.objects[key] = {"body": copy.deepcopy(updater(existing)), "etag": self._next()}
        return True

    # --- binary attachments ---
    def get_bytes(self, key):
        return self.blobs.get(key)

    def object_exists(self, key):
        return key in self.blobs

    def add_attachment(self, filename: str, data: bytes = b"PK-docx"):
        from app.config import settings
        self.blobs[f"{settings.attachments_prefix}{filename}"] = data


@pytest.fixture
def s3(monkeypatch):
    import app.api.webhooks as webhooks
    import app.services.approvals as approvals
    import app.services.attachments as attachments
    import app.services.history as history
    import app.services.processing_state as processing_state

    fake = FakeS3()
    for module, names in {
        processing_state: ["put_new", "get_object", "get_object_with_etag", "put_conditional", "put_unconditional"],
        history: ["get_object", "update_conditional"],
        approvals: ["get_object", "put_new", "put_unconditional"],
        webhooks: ["get_object", "put_new"],
        attachments: ["get_bytes", "object_exists"],
    }.items():
        for name in names:
            monkeypatch.setattr(module, name, getattr(fake, name))
    return fake


class FakeGmailMessage:
    def __init__(self, msg_id, subject, body, sender="tester@vriodigital.com",
                 display="Tess Tester", thread="thread-1", ms=1_766_300_000_000):
        self.id = msg_id
        self.subject = subject
        self.body = body
        self.sender_email = sender
        self.sender_display = display
        self.thread_id = thread
        self.internal_date_ms = ms

    def is_automated(self):
        return False

    def is_bulk(self):
        return False

    def has_different_reply_to(self):
        return False


@pytest.fixture
def gmail_msg():
    return FakeGmailMessage


@pytest.fixture
def sent(monkeypatch, questions):
    """Capture outgoing Chat/Gmail sends and serve the scenario JSON."""
    import app.services.processor as processor

    box = types.SimpleNamespace(gmail=[], chat=[], sleeps=[], fail_gmail=False, existing_reply="")

    def send_reply(original, body, assistant, attachments):
        if box.fail_gmail:
            raise RuntimeError("gmail down")
        box.gmail.append({"thread": original.thread_id, "body": body, "files": [n for n, _ in attachments]})
        return f"sent-{len(box.gmail)}"

    def send_message(space, text, request_id):
        box.chat.append({"space": space, "text": text})
        return {"name": f"{space}/messages/reply-{len(box.chat)}"}

    monkeypatch.setattr(processor, "get_questions", lambda force=False: copy.deepcopy(questions))
    monkeypatch.setattr(processor.gmail_api, "send_reply", send_reply)
    monkeypatch.setattr(processor.gmail_api, "find_sent_reply", lambda m, a: box.existing_reply)
    monkeypatch.setattr(processor.chat_api, "send_message", send_message)
    monkeypatch.setattr(processor.time, "sleep", lambda s: box.sleeps.append(s))
    return box
