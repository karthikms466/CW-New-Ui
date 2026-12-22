"""Acceptance-style tests for the Jordan automation requirements.

Runs against the real scenario JSON (tests/fixtures/questions.json) with an in-memory
S3 and captured Chat/Gmail sends, so every scenario path can be checked offline.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.integrations import directory
from app.services import approvals as approval_svc
from app.services import history as hist_svc
from app.services import processing_state as ps
from app.services.matcher import (
    DEFAULT_FALLBACK_TEXT,
    METHOD_EXACT,
    METHOD_FALLBACK,
    METHOD_KEYWORD,
    METHOD_SUBJECT,
    build_trace,
    fallback_reply,
    fallback_text,
    match_chat_detailed,
    match_gmail_detailed,
    render_deep,
    sender_context,
)
from app.services.processor import (
    process_chat_message,
    process_gmail_message,
    reply_delay_remaining,
)

SENDER = "tester@vriodigital.com"
SPACE = "spaces/AAA"

COMMITTEE_SUBJECT = "Committee note: Dunmoor East"
COMMITTEE_BODY = "Can you draft a committee note on Dunmoor East Filter Media Renewal for the 5 November committee?"
KESTREL_SUBJECT = "Fwd: Kestrel Valley clearwell budget revision"
KESTREL_BODY = "Katya's request for Kestrel Valley from 9 October is below. Please raise the WIN budget revision and send me the request form."
COMMITTEE_DOC = "Committee_note_Dunmoor_East_Filter_Media_Renewal.docx"
KESTREL_DOC = "WIN_budget_revision_request_Kestrel_Valley.docx"


def chat(text, msg_id="spaces/AAA/messages/m1", created=None):
    return {"name": msg_id, "text": text, "createTime": created or datetime.now(timezone.utc).isoformat()}


def gmail_history(s3):
    return (s3.get_object("assistants/jordan/history/gmail.json") or {}).get("records", [])


def chat_history(s3):
    return (s3.get_object("assistants/jordan/history/chat.json") or {}).get("records", [])


# ---------------------------------------------------------------------------
# 3.2 Matching and fallback
# ---------------------------------------------------------------------------

def test_scenario_json_has_the_expected_scenarios(questions):
    chat_ids = [c["id"] for c in questions["chat"]]
    types = [c["type"] for c in questions["chat"]]
    assert [e["id"] for e in questions["email"]] == ["s29", "s30"]
    assert sum(1 for t in types if t.startswith("Built-in miss")) == 3
    assert len(chat_ids) == len(set(chat_ids))


@pytest.mark.parametrize("scenario_index", range(16))
def test_every_chat_scenario_matches_its_own_question_exactly(questions, scenario_index):
    scenario = questions["chat"][scenario_index]
    hit, method = match_chat_detailed(scenario["match"]["text"], questions["chat"])
    assert hit is not None and hit["id"] == scenario["id"]
    assert method == METHOD_EXACT


@pytest.mark.parametrize("scenario_index", range(16))
def test_every_chat_scenario_keywords_match_only_itself(questions, scenario_index):
    scenario = questions["chat"][scenario_index]
    text = " ".join(scenario["match"]["keywords"])
    hit, method = match_chat_detailed(text, questions["chat"])
    assert hit is not None and hit["id"] == scenario["id"], "keywords of one question matched another"
    assert method in (METHOD_KEYWORD, METHOD_EXACT)


def test_unknown_text_gets_the_fallback(questions):
    hit, method = match_chat_detailed("what is the weather", questions["chat"])
    assert (hit, method) == (None, None)


def test_gmail_matching_reports_subject_and_keywords(questions):
    hit, method = match_gmail_detailed(COMMITTEE_SUBJECT, COMMITTEE_BODY, questions)
    assert hit["id"] == "s29" and method == METHOD_SUBJECT
    hit, _ = match_gmail_detailed(KESTREL_SUBJECT, KESTREL_BODY, questions)
    assert hit["id"] == "s30"


def test_fallback_text_comes_from_the_json(questions):
    assert fallback_text(questions) == questions["fallback_reply"]["text"]
    assert fallback_reply(questions)["context_weave_tag"] == "Passed"


def test_fallback_uses_a_changed_json_value():
    custom = {"fallback_reply": {"text": "Custom fallback.", "context_weave_tag": "Passed"}}
    assert fallback_text(custom) == "Custom fallback."


def test_fallback_default_when_json_has_none():
    assert fallback_text({}) == DEFAULT_FALLBACK_TEXT
    assert fallback_text() == DEFAULT_FALLBACK_TEXT


# ---------------------------------------------------------------------------
# 3.1 Placeholders and Google Directory
# ---------------------------------------------------------------------------

def test_placeholders_use_directory_details_when_found():
    ctx = sender_context("t@vriodigital.com", "T", {"name": "Tess Tester", "first_name": "Tess", "title": "Engineer"})
    assert ctx["first_name"] == "Tess" and ctx["sender_name"] == "Tess Tester"
    assert ctx["sender_title"] == "Engineer" and ctx["sender_email"] == "t@vriodigital.com"


def test_placeholders_fall_back_to_the_domain_as_title():
    ctx = sender_context("tess.tester@vriodigital.com")
    assert ctx["sender_title"] == "vriodigital.com"
    assert ctx["first_name"] == "Tess"


def test_directory_person_is_picked_by_email():
    people = [
        {"emailAddresses": [{"value": "other@vriodigital.com"}], "names": [{"displayName": "Other"}]},
        {
            "emailAddresses": [{"value": "tess@vriodigital.com"}],
            "names": [{"displayName": "Tess Tester", "givenName": "Tess"}],
            "organizations": [{"title": "Program Manager"}],
        },
    ]
    assert directory._pick(people, "tess@vriodigital.com") == {
        "name": "Tess Tester", "first_name": "Tess", "title": "Program Manager",
    }
    assert directory._pick(people, "nobody@vriodigital.com") is None


def test_directory_failure_never_blocks_a_reply(monkeypatch):
    monkeypatch.setattr(settings, "directory_lookup_enabled", True)
    monkeypatch.setattr(directory, "_service", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    directory._cache.clear()
    assert directory.lookup("someone@vriodigital.com") is None


# ---------------------------------------------------------------------------
# 3.3 / 5.1 Google Chat
# ---------------------------------------------------------------------------

def test_chat_answer_is_sent_in_the_same_space_and_recorded_after(s3, sent, questions):
    process_chat_message(SPACE, chat("How many large projects are over 10% right now?"), SENDER, "Tess Tester")
    assert len(sent.chat) == 1 and sent.chat[0]["space"] == SPACE
    assert "Nine of the 1,419 large projects" in sent.chat[0]["text"]
    (rec,) = chat_history(s3)
    assert rec["scenarioId"] == "s31" and rec["matchMethod"] == METHOD_EXACT
    assert rec["contextWeaveTag"] == "Answered" and rec["status"] == "REPLIED"
    assert rec["question"].startswith("How many") and rec["answer"]
    assert rec["trace"]["matchMethod"] == METHOD_EXACT
    assert "{sender_name}" not in json.dumps(rec["trace"]), "trace placeholders must be rendered"
    assert [e["event"] for e in rec["events"]][-1] == "reply sent"


def test_chat_keyword_match_is_recorded(s3, sent):
    process_chat_message(SPACE, chat("tell me how many large projects are over budget"), SENDER, "Tess Tester")
    (rec,) = chat_history(s3)
    assert rec["scenarioId"] == "s31" and rec["matchMethod"] == METHOD_KEYWORD


@pytest.mark.parametrize("text,sid", [
    ("What's Grace Okafor's mobile number?", "s43"),
    ("What does the FY27 capital envelope paper say?", "s44"),
])
def test_chat_refusal_explains_why_and_is_tagged_refused(s3, sent, text, sid):
    process_chat_message(SPACE, chat(text), SENDER, "Tess Tester")
    (rec,) = chat_history(s3)
    assert rec["scenarioId"] == sid and rec["contextWeaveTag"] == "Refused"
    assert rec["trace"].get("refusal_reason"), "a refusal must record why it did not answer"
    assert len(sent.chat) == 1


def test_chat_fallback_uses_the_json_text_and_passed_tag(s3, sent, questions):
    process_chat_message(SPACE, chat("what is the weather today"), SENDER, "Tess Tester")
    assert sent.chat[0]["text"].strip() == questions["fallback_reply"]["text"]
    (rec,) = chat_history(s3)
    assert rec["scenarioId"] is None and rec["matchMethod"] == METHOD_FALLBACK
    assert rec["contextWeaveTag"] == "Passed"
    assert "Nothing was guessed" in rec["trace"]["decision"]


def test_chat_reply_waits_about_four_seconds_from_the_message(s3, sent):
    just_now = datetime.now(timezone.utc).isoformat()
    process_chat_message(SPACE, chat("How much contingency is left across the program?", created=just_now), SENDER, "Tess")
    assert len(sent.sleeps) == 1 and 3.0 <= sent.sleeps[0] <= 4.0


def test_reply_delay_counts_from_when_the_message_was_sent():
    now = datetime(2026, 12, 21, 10, 0, 10, tzinfo=timezone.utc)
    sent_at = (now - timedelta(seconds=1)).isoformat()
    assert reply_delay_remaining(sent_at, 4, now) == pytest.approx(3.0)
    assert reply_delay_remaining((now - timedelta(seconds=9)).isoformat(), 4, now) == 0.0
    assert reply_delay_remaining(None, 4, now) == 4.0
    assert reply_delay_remaining("garbage", 4, now) == 4.0
    assert reply_delay_remaining(sent_at, 0, now) == 0.0
    assert reply_delay_remaining(sent_at.replace("+00:00", "Z"), 4, now) == pytest.approx(3.0)


def test_chat_message_is_never_answered_twice(s3, sent):
    msg = chat("How many large projects are over 10% right now?")
    process_chat_message(SPACE, msg, SENDER, "Tess")
    process_chat_message(SPACE, msg, SENDER, "Tess")
    assert len(sent.chat) == 1 and len(chat_history(s3)) == 1


def test_chat_send_failure_creates_no_conversation(s3, sent, monkeypatch):
    import app.services.processor as processor
    monkeypatch.setattr(processor.chat_api, "send_message", lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
    process_chat_message(SPACE, chat("How many large projects are over 10% right now?"), SENDER, "Tess")
    assert chat_history(s3) == []


def test_chat_trace_contains_no_secrets(s3, sent):
    process_chat_message(SPACE, chat("How many large projects are over 10% right now?"), SENDER, "Tess")
    blob = json.dumps(chat_history(s3)[0]).lower()
    for needle in ("refresh_token", "client_secret", "access_token", "bearer", "test-secret"):
        assert needle not in blob


# ---------------------------------------------------------------------------
# 4.1 E2: immediate email reply (Kestrel Valley)
# ---------------------------------------------------------------------------

def test_e2_replies_once_in_thread_with_attachment_then_records_finished_goal(s3, sent, gmail_msg):
    s3.add_attachment(KESTREL_DOC)
    msg = gmail_msg("g-e2", KESTREL_SUBJECT, KESTREL_BODY, thread="thread-e2")
    process_gmail_message(msg)
    process_gmail_message(msg)  # a second pass must not send again
    assert len(sent.gmail) == 1
    assert sent.gmail[0]["thread"] == "thread-e2" and sent.gmail[0]["files"] == [KESTREL_DOC]
    assert "Hi Tess," in sent.gmail[0]["body"]
    (rec,) = gmail_history(s3)
    assert rec["scenarioId"] == "s30" and rec["status"] == "REPLIED"
    assert rec["goal"]["status"] == "finished"
    assert rec["creation"]["file"] == KESTREL_DOC and rec["creation"]["status"] == "final"
    assert rec["needsYou"] == [] and rec["needsSignOff"] is False
    assert rec["contextWeaveTag"] == "Became work"
    assert rec["onArrival"] and rec["onSignOff"] is None
    assert rec["matchMethod"] == METHOD_SUBJECT and rec["trace"]["matchMethod"] == METHOD_SUBJECT
    assert rec["threadId"] == "thread-e2" and rec["messageId"] == "g-e2"


def test_e2_without_its_document_sends_nothing_and_does_not_finish_the_goal(s3, sent, gmail_msg):
    process_gmail_message(gmail_msg("g-e2", KESTREL_SUBJECT, KESTREL_BODY))
    assert sent.gmail == []
    (rec,) = gmail_history(s3)
    assert rec["status"] == "WAITING_FOR_ATTACHMENT" and rec["goal"]["status"] == "waiting"


def test_e2_recovers_when_the_document_appears_without_duplicating_the_conversation(s3, sent, gmail_msg):
    msg = gmail_msg("g-e2", KESTREL_SUBJECT, KESTREL_BODY)
    process_gmail_message(msg)
    s3.add_attachment(KESTREL_DOC)
    process_gmail_message(msg)
    assert len(sent.gmail) == 1
    (rec,) = gmail_history(s3)
    assert rec["status"] == "REPLIED" and rec["goal"]["status"] == "finished"


def test_failed_gmail_send_does_not_finish_the_goal(s3, sent, gmail_msg):
    s3.add_attachment(KESTREL_DOC)
    sent.fail_gmail = True
    process_gmail_message(gmail_msg("g-e2", KESTREL_SUBJECT, KESTREL_BODY))
    assert sent.gmail == []
    assert not any(r["status"] == "REPLIED" for r in gmail_history(s3))
    assert ps.load("gmail", "g-e2").status == "SEND_UNCERTAIN"


def test_uncertain_send_is_not_repeated_when_the_reply_is_already_in_the_thread(s3, sent, gmail_msg):
    s3.add_attachment(KESTREL_DOC)
    msg = gmail_msg("g-e2", KESTREL_SUBJECT, KESTREL_BODY)
    sent.fail_gmail = True
    process_gmail_message(msg)
    sent.fail_gmail = False
    sent.existing_reply = "already-sent-123"   # Gmail shows the reply did go out
    process_gmail_message(msg)
    assert sent.gmail == []
    (rec,) = gmail_history(s3)
    assert rec["status"] == "REPLIED" and rec["providerReplyId"] == "already-sent-123"


def test_uncertain_send_is_retried_when_nothing_was_sent(s3, sent, gmail_msg):
    s3.add_attachment(KESTREL_DOC)
    msg = gmail_msg("g-e2", KESTREL_SUBJECT, KESTREL_BODY)
    sent.fail_gmail = True
    process_gmail_message(msg)
    sent.fail_gmail = False
    process_gmail_message(msg)
    assert len(sent.gmail) == 1


def test_email_from_an_unauthorised_sender_gets_no_reply(s3, sent, gmail_msg):
    s3.add_attachment(KESTREL_DOC)
    process_gmail_message(gmail_msg("g-x", KESTREL_SUBJECT, KESTREL_BODY, sender="stranger@example.com"))
    assert sent.gmail == [] and gmail_history(s3) == []


# ---------------------------------------------------------------------------
# 4.2 E1: approval-based email reply (Dunmoor East)
# ---------------------------------------------------------------------------

def arrive_e1(s3, gmail_msg, msg_id="g-e1"):
    s3.add_attachment(COMMITTEE_DOC)
    msg = gmail_msg(msg_id, COMMITTEE_SUBJECT, COMMITTEE_BODY, thread="thread-e1")
    process_gmail_message(msg)
    return msg


def test_e1_arrival_sends_nothing_and_creates_the_pending_conversation(s3, sent, gmail_msg):
    arrive_e1(s3, gmail_msg)
    assert sent.gmail == []
    (rec,) = gmail_history(s3)
    assert rec["scenarioId"] == "s29" and rec["status"] == "WAITING_FOR_SIGN_OFF"
    assert rec["answer"] is None and rec["replyText"] is None, "only the sender's message at first"
    assert rec["question"] == COMMITTEE_BODY
    assert rec["goal"]["status"] == "waiting"
    assert rec["goal"]["title"] == "Committee note: Dunmoor East Filter Media Renewal"
    assert rec["creation"] == {"title": "Committee note: Dunmoor East Filter Media Renewal",
                               "file": COMMITTEE_DOC, "status": "draft"}
    assert rec["needsSignOff"] is True and rec["needsYou"] == ["Sign off"]
    assert rec["contextWeaveTag"] == "Became work"
    assert rec["onArrival"] and rec["onSignOff"]
    assert rec["trace"]["matchMethod"] == METHOD_SUBJECT


def test_e1_waiting_message_is_not_saved_again_on_later_passes(s3, sent, gmail_msg):
    msg = arrive_e1(s3, gmail_msg)
    for _ in range(5):
        process_gmail_message(msg)
    assert len(gmail_history(s3)) == 1 and sent.gmail == []


def test_e1_sign_off_sends_one_reply_and_updates_the_same_conversation(s3, sent, gmail_msg):
    msg = arrive_e1(s3, gmail_msg)
    (before,) = gmail_history(s3)
    result = approval_svc.approve("g-e1", approved_by="nishant.srivastav@vriodigital.com",
                                  source="test", scenario_id="s29")
    assert result["status"] == "approved"
    process_gmail_message(msg)
    process_gmail_message(msg)  # a repeat pass must not send again
    assert len(sent.gmail) == 1
    assert sent.gmail[0]["thread"] == "thread-e1" and sent.gmail[0]["files"] == [COMMITTEE_DOC]
    assert "Hi Tess," in sent.gmail[0]["body"]
    (after,) = gmail_history(s3)                       # same conversation, not a duplicate
    assert after["id"] == before["id"]
    assert after["status"] == "REPLIED" and after["answer"] and after["replyText"]
    assert after["goal"]["status"] == "finished"
    assert after["creation"]["status"] == "signed_off"
    assert after["needsYou"] == []
    assert after["approval"]["by"] == "nishant.srivastav@vriodigital.com"


def test_e1_approval_cannot_be_applied_twice(s3, sent, gmail_msg):
    msg = arrive_e1(s3, gmail_msg)
    approval_svc.approve("g-e1", approved_by="a@vriodigital.com", source="test")
    assert approval_svc.approve("g-e1", approved_by="a@vriodigital.com", source="test")["status"] == "already_approved"
    process_gmail_message(msg)
    assert approval_svc.approve("g-e1", approved_by="a@vriodigital.com", source="test")["status"] == "already_processed"
    process_gmail_message(msg)
    assert len(sent.gmail) == 1


def test_e1_approval_for_the_wrong_scenario_is_rejected(s3, sent, gmail_msg):
    arrive_e1(s3, gmail_msg)
    with pytest.raises(approval_svc.ApprovalError) as err:
        approval_svc.approve("g-e1", approved_by="a@vriodigital.com", source="test", scenario_id="s30")
    assert err.value.status_code == 409


def test_approval_for_an_unknown_message_is_rejected(s3, sent):
    with pytest.raises(approval_svc.ApprovalError) as err:
        approval_svc.approve("nope", approved_by="a@vriodigital.com", source="test")
    assert err.value.status_code == 404


def test_a_legacy_approval_without_scenario_id_is_not_trusted(s3, sent, gmail_msg):
    from app.integrations.s3 import approval_key
    msg = arrive_e1(s3, gmail_msg)
    s3.put_unconditional(approval_key("g-e1"), {"decision": "approve", "scenario_id": None})
    process_gmail_message(msg)
    assert sent.gmail == []                       # old-style approval does not release the reply
    approval_svc.approve("g-e1", approved_by="a@vriodigital.com", source="test")   # replaces it
    process_gmail_message(msg)
    assert len(sent.gmail) == 1


def test_e1_sign_off_with_missing_document_waits_then_sends_once(s3, sent, gmail_msg):
    msg = gmail_msg("g-e1", COMMITTEE_SUBJECT, COMMITTEE_BODY, thread="thread-e1")
    process_gmail_message(msg)                                    # arrival, document not uploaded yet
    assert gmail_history(s3)[0]["creation"]["status"] == "missing"
    approval_svc.approve("g-e1", approved_by="a@vriodigital.com", source="test")
    process_gmail_message(msg)
    assert sent.gmail == []                                       # no reply without the document
    s3.add_attachment(COMMITTEE_DOC)
    process_gmail_message(msg)
    assert len(sent.gmail) == 1 and len(gmail_history(s3)) == 1


# ---------------------------------------------------------------------------
# 4.2 Workflow B: Context Weave sign-off event
# ---------------------------------------------------------------------------

def signed(body: dict, secret: str = "test-secret") -> tuple[bytes, dict]:
    raw = json.dumps(body).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return raw, {"X-CW-Signature": f"sha256={sig}", "Content-Type": "application/json"}


@pytest.fixture
def api():
    from app.main import app
    return TestClient(app)


URL = "/api/v1/webhooks/context-weave/sign-off"


def event(**over):
    base = {"event_id": "evt-1", "scenario_id": "s29", "decision": "approve",
            "message_id": "g-e1", "approved_by": "nishant.srivastav@vriodigital.com"}
    base.update(over)
    return base


def test_webhook_sign_off_releases_the_reply_exactly_once(s3, sent, gmail_msg, api):
    msg = arrive_e1(s3, gmail_msg)
    raw, headers = signed(event())
    r = api.post(URL, content=raw, headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    # Context Weave retries the same event: acknowledged, not applied again
    r2 = api.post(URL, content=raw, headers=headers)
    assert r2.status_code == 200 and r2.json()["status"] == "duplicate_event"
    process_gmail_message(msg)
    process_gmail_message(msg)
    assert len(sent.gmail) == 1
    # A new event id for the already-finished conversation changes nothing
    raw3, headers3 = signed(event(event_id="evt-2"))
    assert api.post(URL, content=raw3, headers=headers3).json()["status"] == "already_processed"
    assert len(sent.gmail) == 1


def test_webhook_can_identify_the_conversation_by_its_record_id(s3, sent, gmail_msg, api):
    arrive_e1(s3, gmail_msg)
    conv_id = gmail_history(s3)[0]["id"]
    raw, headers = signed(event(message_id=None, conversation_id=conv_id))
    assert api.post(URL, content=raw, headers=headers).json()["status"] == "approved"


def test_webhook_rejects_a_bad_signature(s3, sent, gmail_msg, api):
    arrive_e1(s3, gmail_msg)
    raw, headers = signed(event(), secret="wrong")
    assert api.post(URL, content=raw, headers=headers).status_code == 401
    assert api.post(URL, content=raw).status_code == 401
    assert approval_svc.get_valid("g-e1", "s29") is None


def test_webhook_rejects_the_wrong_scenario(s3, sent, gmail_msg, api):
    arrive_e1(s3, gmail_msg)
    raw, headers = signed(event(scenario_id="s30"))
    assert api.post(URL, content=raw, headers=headers).status_code == 409
    assert approval_svc.get_valid("g-e1", "s29") is None


def test_webhook_failed_delivery_can_be_retried(s3, sent, gmail_msg, api):
    raw, headers = signed(event())
    assert api.post(URL, content=raw, headers=headers).status_code == 404     # email not seen yet
    arrive_e1(s3, gmail_msg)
    assert api.post(URL, content=raw, headers=headers).json()["status"] == "approved"


def test_webhook_rejects_a_malformed_event(s3, api):
    raw, headers = signed({"event_id": "x"})
    assert api.post(URL, content=raw, headers=headers).status_code == 400
    raw, headers = signed(event(decision="reject"))
    assert api.post(URL, content=raw, headers=headers).status_code == 400


def test_webhook_is_off_without_a_secret(s3, api, monkeypatch):
    monkeypatch.setattr(settings, "context_weave_webhook_secret", "")
    raw, headers = signed(event())
    assert api.post(URL, content=raw, headers=headers).status_code == 503


# ---------------------------------------------------------------------------
# Trace rendering
# ---------------------------------------------------------------------------

def test_render_deep_fills_nested_placeholders():
    out = render_deep({"a": ["Hi {first_name}", {"b": "{sender_title}"}], "n": 3},
                      {"first_name": "Tess", "sender_title": "Engineer"})
    assert out == {"a": ["Hi Tess", {"b": "Engineer"}], "n": 3}


def test_build_trace_for_a_matched_scenario(questions):
    scenario = next(c for c in questions["chat"] if c["id"] == "s31")
    ctx = sender_context(SENDER, "Tess Tester")
    trace = build_trace(scenario, ctx, METHOD_KEYWORD, questions)
    assert trace["matchMethod"] == METHOD_KEYWORD
    assert "Tess Tester" in trace["who"] and "{" not in trace["who"]


def test_in_place_update_removes_old_duplicate_waiting_records(s3, sent, gmail_msg):
    msg = arrive_e1(s3, gmail_msg)
    (rec,) = gmail_history(s3)
    # earlier versions saved a fresh waiting record on every pass
    s3.update_conditional("assistants/jordan/history/gmail.json",
                          lambda d: {"records": d["records"] + [dict(rec, id="dup-1"), dict(rec, id="dup-2")]})
    assert len(gmail_history(s3)) == 3
    approval_svc.approve("g-e1", approved_by="a@vriodigital.com", source="test")
    process_gmail_message(msg)
    (after,) = gmail_history(s3)
    assert after["id"] == rec["id"] and after["status"] == "REPLIED"


# ---------------------------------------------------------------------------
# Sign-off button in the Live Jordan inbox
# ---------------------------------------------------------------------------

BUTTON_URL = "/api/v1/public/sign-off"


@pytest.fixture
def button_on(monkeypatch):
    monkeypatch.setattr(settings, "public_signoff_enabled", True)


def test_inbox_button_releases_the_waiting_reply_once(s3, sent, gmail_msg, api, button_on):
    msg = arrive_e1(s3, gmail_msg)
    body = {"message_id": "g-e1", "scenario_id": "s29", "approved_by": "Nishant.Srivastav@vriodigital.com"}
    r = api.post(BUTTON_URL, json=body)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert api.post(BUTTON_URL, json=body).json()["status"] == "already_approved"   # double click
    process_gmail_message(msg)
    process_gmail_message(msg)
    assert len(sent.gmail) == 1 and sent.gmail[0]["files"] == [COMMITTEE_DOC]
    (rec,) = gmail_history(s3)
    assert rec["approval"] == {"by": "nishant.srivastav@vriodigital.com",
                               "at": rec["approval"]["at"], "source": "inbox_button"}
    assert api.post(BUTTON_URL, json=body).json()["status"] == "already_processed"


def test_inbox_button_is_off_by_default(s3, sent, gmail_msg, api, monkeypatch):
    monkeypatch.setattr(settings, "public_signoff_enabled", False)
    arrive_e1(s3, gmail_msg)
    r = api.post(BUTTON_URL, json={"message_id": "g-e1", "approved_by": "a@vriodigital.com"})
    assert r.status_code == 503 and approval_svc.get_valid("g-e1", "s29") is None


def test_inbox_button_needs_a_workspace_account(s3, sent, gmail_msg, api, button_on):
    arrive_e1(s3, gmail_msg)
    for who in ("someone@example.com", "vriodigital.com", "x@vriodigital.com.evil.io", ""):
        r = api.post(BUTTON_URL, json={"message_id": "g-e1", "approved_by": who})
        assert r.status_code == 403, who
    assert approval_svc.get_valid("g-e1", "s29") is None


def test_inbox_button_refuses_wrong_scenario_unknown_and_non_waiting(s3, sent, gmail_msg, api, button_on):
    arrive_e1(s3, gmail_msg)
    base = {"approved_by": "a@vriodigital.com"}
    assert api.post(BUTTON_URL, json={**base, "message_id": "g-e1", "scenario_id": "s30"}).status_code == 409
    assert api.post(BUTTON_URL, json={**base, "message_id": "nope"}).status_code == 404
    s3.add_attachment(KESTREL_DOC)
    process_gmail_message(gmail_msg("g-e2", KESTREL_SUBJECT, KESTREL_BODY))      # already replied
    assert api.post(BUTTON_URL, json={**base, "message_id": "g-e2"}).json()["status"] == "already_processed"
    assert len(sent.gmail) == 1
