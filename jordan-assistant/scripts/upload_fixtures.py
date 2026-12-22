"""Upload questions.json and DOCX attachments to S3.

Usage:
  python scripts/upload_fixtures.py --questions path/to/questions.json
  python scripts/upload_fixtures.py --attachments path/to/attachments/
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import boto3

from app.config import settings


def upload_questions(path: str) -> None:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data.get("chat"), list) or not isinstance(data.get("email"), list):
        print("ERROR: questions.json missing 'chat' or 'email' arrays")
        sys.exit(1)
    s3 = boto3.client("s3", region_name=settings.aws_region)
    s3.put_object(
        Bucket=settings.s3_bucket,
        Key=settings.questions_key,
        Body=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )
    print(f"Uploaded: {settings.questions_key}")


def upload_attachments(directory: str) -> None:
    s3 = boto3.client("s3", region_name=settings.aws_region)
    for filename in os.listdir(directory):
        if not filename.endswith(".docx"):
            continue
        if os.sep in filename or "/" in filename:
            print(f"Skipping unsafe filename: {filename}")
            continue
        path = os.path.join(directory, filename)
        key = f"{settings.attachments_prefix}{filename}"
        with open(path, "rb") as f:
            s3.put_object(
                Bucket=settings.s3_bucket,
                Key=key,
                Body=f.read(),
                ContentType=(
                    "application/vnd.openxmlformats-officedocument"
                    ".wordprocessingml.document"
                ),
            )
        print(f"Uploaded: {key}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", help="Path to questions.json")
    parser.add_argument("--attachments", help="Directory of .docx files")
    args = parser.parse_args()

    if args.questions:
        upload_questions(args.questions)
    if args.attachments:
        upload_attachments(args.attachments)
    if not args.questions and not args.attachments:
        parser.print_help()


if __name__ == "__main__":
    main()
