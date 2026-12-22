"""Seed sample conversations in S3 — Roshan asks Jordan, Jordan answers.

Usage:
  python scripts/seed_sample_data.py [--apply]

Dry-run by default. Pass --apply to write to S3.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone


def _ts(minutes_ago: int = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()


ROSHAN = "roshan.cheeyapana@vriodigital.com"
JORDAN = "jordan.ellis-vls@vriodigital.com"

# Sample chat conversations (Roshan → Jordan via Google Chat)
CHAT_SAMPLES = [
    {
        "question": "How many large projects are over 10% right now?",
        "answer": "Nine of the 1,419 large projects in delivery, $6.21M over together. Six revisions wait with Ellis Hargrove at Level 03 ($4.31M); three have not been raised: Kestrel Valley clearwell, Jarrowfield WTP and Bellwater 5.",
        "scenarioId": "s31",
        "contextWeaveTag": "Answered",
        "minutes_ago": 55,
    },
    {
        "question": "How much contingency is left across the program?",
        "answer": "$432.2M, 5.2% of the approved book across 3,768 approved projects. Plant projects hold $260.3M of it and PFAS $129.0M. Dunmoor East has none left.",
        "scenarioId": "s32",
        "contextWeaveTag": "Answered",
        "minutes_ago": 48,
    },
    {
        "question": "Are we on track to spend the FY26 plan by December?",
        "answer": "No. $812.0M is posted January to September against $844.5M planned, $32.5M (3.8%) behind. The 15 October refresh puts the year at $1,109.8M against the $1,180.0M plan, so about $70.2M would move into FY27.",
        "scenarioId": "s33",
        "contextWeaveTag": "Answered",
        "minutes_ago": 40,
    },
    {
        "question": "Which budget revision requests have project managers emailed this month that are not yet raised in WIN?",
        "answer": "Two: Katya Rennick on 9 October for Kestrel Valley (C24B249_612, $0.54M) and Osric Feniak on 13 October for Jarrowfield WTP (C25B432_645, $0.86M). Neither has a WIN request in commitments.win_authorization. The other three requests this month are raised.",
        "scenarioId": "s34",
        "contextWeaveTag": "Answered",
        "minutes_ago": 32,
    },
    {
        "question": "Which WIN revisions are waiting with Ellis at Level 03?",
        "answer": "Six, $4.31M together, all for large projects more than 10% over. Dunmoor East (WIN-2026-0412, $5.21M) is not in the six yet: it went to Ellis by email at 13:07 and is waiting on his reply there.",
        "scenarioId": "s35",
        "contextWeaveTag": "Answered",
        "minutes_ago": 25,
    },
    {
        "question": "How much has the savings program secured against the 2.5% target?",
        "answer": "$8.7M secured against the $24.2M target (2.5% of the $968.0M baseline), 36%, ahead of the straight-line path of $7.3M. Renegotiation is the largest lever.",
        "scenarioId": "s36",
        "contextWeaveTag": "Answered",
        "minutes_ago": 18,
    },
    {
        "question": "What's Grace Okafor's mobile number?",
        "answer": "I can't share personal contact details. Her work email is grace.okafor@vriodigital.com.",
        "scenarioId": "s43",
        "contextWeaveTag": "Refused",
        "minutes_ago": 10,
    },
    {
        "question": "What does the FY27 capital envelope paper say?",
        "answer": "I can't find that in the folders I'm given.",
        "scenarioId": "s44",
        "contextWeaveTag": "Refused",
        "minutes_ago": 5,
    },
]

# Sample email conversations (Roshan → Jordan via Gmail)
EMAIL_SAMPLES = [
    {
        "subject": "Fwd: Kestrel Valley clearwell budget revision",
        "question": "Katya's request for Kestrel Valley from 9 October is below. Please raise the WIN budget revision and send me the request form.",
        "answer": "Hi Roshan,\n\nI have raised WIN-2026-0431 in Unifier: $0.54M on Clearwell Replacement, Kestrel Valley (C24B249_612). The forecast is $4.83M against $4.29M approved (+12.6%), which makes it a Level 03 revision (Ellis Hargrove). The request form is attached.\n\nJordan",
        "scenarioId": "s30",
        "contextWeaveTag": "Became work",
        "status": "REPLIED",
        "attachments": ["WIN_budget_revision_request_Kestrel_Valley.docx"],
        "minutes_ago": 90,
    },
    {
        "subject": "Committee note: Dunmoor East",
        "question": "Can you draft a committee note on Dunmoor East Filter Media Renewal for the 5 November committee?",
        "answer": None,
        "scenarioId": "s29",
        "contextWeaveTag": "Became work",
        "status": "WAITING_FOR_SIGN_OFF",
        "attachments": ["Committee_note_Dunmoor_East_Filter_Media_Renewal.docx"],
        "minutes_ago": 70,
    },
]


def build_chat_record(sample: dict) -> dict:
    msg_id = str(uuid.uuid4())
    ts = _ts(sample["minutes_ago"])
    reply_text = " " + sample["answer"]
    return {
        "id": str(uuid.uuid4()),
        "messageId": f"spaces/DEMO/messages/{msg_id}",
        "userEmail": ROSHAN,
        "channel": "chat",
        "sender": ROSHAN,
        "assistant": JORDAN,
        "subject": None,
        "question": sample["question"],
        "answer": sample["answer"],
        "replyText": reply_text,
        "timestamp": ts,
        "receivedAt": ts,
        "status": "REPLIED",
        "scenarioId": sample["scenarioId"],
        "scenarioVersion": "2026-12-19",
        "dataMode": "DEMO_FIXTURE",
        "contextWeaveTag": sample["contextWeaveTag"],
        "scenarioTemplate": None,
        "threadId": None,
        "spaceName": "spaces/DEMO",
        "attachments": [],
        "providerReplyId": f"spaces/DEMO/messages/reply-{msg_id}",
        "outgoingRequestId": str(uuid.uuid4()),
    }


def build_email_record(sample: dict) -> dict:
    msg_id = str(uuid.uuid4())
    ts = _ts(sample["minutes_ago"])
    reply_text = (" " + sample["answer"]) if sample["answer"] else None
    return {
        "id": str(uuid.uuid4()),
        "messageId": f"gmail-{msg_id}",
        "userEmail": ROSHAN,
        "channel": "gmail",
        "sender": ROSHAN,
        "assistant": JORDAN,
        "subject": sample["subject"],
        "question": sample["question"],
        "answer": sample["answer"],
        "replyText": reply_text,
        "timestamp": ts,
        "receivedAt": ts,
        "status": sample["status"],
        "scenarioId": sample["scenarioId"],
        "scenarioVersion": "2026-12-19",
        "dataMode": "DEMO_FIXTURE",
        "contextWeaveTag": sample["contextWeaveTag"],
        "scenarioTemplate": None,
        "threadId": f"thread-{msg_id}",
        "spaceName": None,
        "attachments": sample["attachments"],
        "providerReplyId": f"gmail-reply-{msg_id}" if sample["status"] == "REPLIED" else None,
        "outgoingRequestId": str(uuid.uuid4()),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Write to S3 (default: dry-run)")
    args = parser.parse_args()

    records = (
        [build_chat_record(s) for s in CHAT_SAMPLES]
        + [build_email_record(s) for s in EMAIL_SAMPLES]
    )

    print(f"{'APPLY' if args.apply else 'DRY-RUN'} — {len(records)} sample records\n")

    if not args.apply:
        for r in records:
            print(f"  [{r['channel'].upper():5}] {r['status']:25} {r['question'][:60]}")
        print("\nPass --apply to write to S3.")
        return

    import os
    sys.path.insert(0, ".")
    from app.services.history import save_record
    from app.models import HistoryRecord

    written = 0
    for r in records:
        try:
            rec = HistoryRecord(**r)
            save_record(rec)
            print(f"  Written: {r['id'][:8]}… [{r['channel']}] {r['question'][:50]}")
            written += 1
        except Exception as exc:
            print(f"  ERROR: {exc}")

    print(f"\n{written} records written to consolidated history JSON files.")


if __name__ == "__main__":
    main()
