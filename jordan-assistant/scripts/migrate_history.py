"""Migrate existing chat.json / gmail.json (Shared Drive format) to S3.

Usage:
  python scripts/migrate_history.py --source /path/to/drive/exports [--apply]
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
from datetime import timezone

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def _now_utc() -> str:
    from datetime import datetime
    return datetime.now(timezone.utc).isoformat()


def migrate(source_dir: str, apply: bool) -> None:
    from app.config import settings
    from app.models import HistoryRecord
    from app.services.history import save_record

    total = rejected = migrated = skipped = 0

    for user_dir in os.listdir(source_dir):
        user_path = os.path.join(source_dir, user_dir)
        if not os.path.isdir(user_path):
            continue
        user_email = user_dir.lower()

        for channel_file in ("chat.json", "gmail.json"):
            fpath = os.path.join(user_path, channel_file)
            if not os.path.exists(fpath):
                continue
            channel = channel_file.replace(".json", "")

            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)

            conversations = data.get("conversations", [])
            for conv in conversations:
                total += 1
                msg_id = conv.get("messageId")
                if not msg_id:
                    logger.warning("skip: missing messageId in %s/%s", user_email, channel)
                    rejected += 1
                    continue

                # Dedup: check if already in S3
                from app.integrations.s3 import list_prefix, get_object
                prefix = f"{settings.s3_prefix}history/{user_email}/{channel}/"
                existing_keys = list_prefix(prefix)
                already = any(
                    (raw := get_object(k)) and raw.get("messageId") == msg_id
                    for k in existing_keys
                )
                if already:
                    logger.info("skip: already migrated %s", msg_id)
                    skipped += 1
                    continue

                record = HistoryRecord(
                    id=conv.get("id") or str(uuid.uuid4()),
                    messageId=msg_id,
                    userEmail=user_email,
                    channel=channel,
                    sender=conv.get("sender", user_email),
                    assistant=conv.get("assistant", settings.assistant_email),
                    subject=conv.get("subject"),
                    question=conv.get("question", ""),
                    answer=conv.get("answer"),
                    replyText=conv.get("replyText"),
                    timestamp=conv.get("timestamp") or _now_utc(),
                    receivedAt=conv.get("receivedAt"),
                    status=conv.get("status", "REPLIED"),
                    scenarioId=conv.get("scenarioId"),
                    scenarioVersion=conv.get("scenarioVersion"),
                    dataMode=conv.get("dataMode", "DEMO_FIXTURE"),
                    contextWeaveTag=conv.get("contextWeaveTag", "Unmatched"),
                    scenarioTemplate=conv.get("scenarioTemplate"),
                    threadId=conv.get("threadId"),
                    spaceName=conv.get("spaceName"),
                    attachments=conv.get("attachments", []),
                    providerReplyId=conv.get("providerReplyId"),
                )

                logger.info(
                    "%s user=%s channel=%s msgId=%s status=%s",
                    "APPLY" if apply else "DRY-RUN",
                    user_email, channel, msg_id, record.status,
                )

                if apply:
                    save_record(record)
                    migrated += 1
                else:
                    migrated += 1  # count in dry-run

    print(f"\nTotal: {total}  Migrated: {migrated}  Skipped: {skipped}  Rejected: {rejected}")
    if not apply:
        print("Dry-run — pass --apply to write to S3")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, help="Directory of exported Drive files")
    parser.add_argument("--apply", action="store_true", help="Write to S3 (default: dry-run)")
    args = parser.parse_args()
    migrate(args.source, args.apply)


if __name__ == "__main__":
    main()
