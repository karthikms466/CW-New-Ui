"""Consolidate individual history JSON files into one file per channel.

Before: assistants/jordan/history/{email}/{channel}/{uuid}.json  (many files)
After:  assistants/jordan/history/chat.json                       (one file)
        assistants/jordan/history/email.json                      (one file)

Usage:
  python scripts/consolidate_history.py          # dry-run
  python scripts/consolidate_history.py --apply  # migrate + delete old files
"""

from __future__ import annotations

import argparse
import json
import sys

import boto3

import os
sys.path.insert(0, ".")
from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    s3 = boto3.client("s3", region_name=settings.aws_region)
    bucket = settings.s3_bucket
    prefix = f"{settings.s3_prefix}history/"

    # List all individual record files (skip the new consolidated files)
    paginator = s3.get_paginator("list_objects_v2")
    individual_keys: list[str] = []
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            # Skip the consolidated files themselves
            if key in (f"{prefix}chat.json", f"{prefix}email.json"):
                continue
            if key.endswith(".json"):
                individual_keys.append(key)

    print(f"Found {len(individual_keys)} individual record files")

    # Read all records
    chat_records: list[dict] = []
    email_records: list[dict] = []

    for key in individual_keys:
        resp = s3.get_object(Bucket=bucket, Key=key)
        raw = json.loads(resp["Body"].read())
        channel = raw.get("channel", "")
        if channel == "gmail":
            email_records.append(raw)
        else:
            chat_records.append(raw)

    # Merge with any existing consolidated data
    for channel_key, new_records in [
        (f"{prefix}chat.json", chat_records),
        (f"{prefix}email.json", email_records),
    ]:
        try:
            resp = s3.get_object(Bucket=bucket, Key=channel_key)
            existing = json.loads(resp["Body"].read())
            existing_ids = {r.get("id") for r in existing.get("records", [])}
        except s3.exceptions.NoSuchKey:
            existing = {"records": []}
            existing_ids = set()

        added = 0
        for r in new_records:
            if r.get("id") not in existing_ids:
                existing["records"].append(r)
                existing_ids.add(r.get("id"))
                added += 1

        label = "chat" if "chat" in channel_key else "email"
        print(f"  {label}.json: {len(existing['records'])} total records ({added} new from individual files)")

        if args.apply:
            s3.put_object(
                Bucket=bucket,
                Key=channel_key,
                Body=json.dumps(existing, ensure_ascii=False, default=str).encode(),
                ContentType="application/json",
            )
            print(f"  Written: {channel_key}")

    if args.apply and individual_keys:
        print(f"\nDeleting {len(individual_keys)} old individual files...")
        # S3 batch delete (max 1000 per call)
        for i in range(0, len(individual_keys), 1000):
            batch = [{"Key": k} for k in individual_keys[i:i+1000]]
            s3.delete_objects(Bucket=bucket, Delete={"Objects": batch})
        print("Done.")
    elif not args.apply:
        print("\nDry-run complete. Pass --apply to migrate and delete old files.")


if __name__ == "__main__":
    main()
