"""Read-only view of the Word documents Jordan attaches (so the inbox can open them in the app).

Same exposure as the public history endpoint the Live Jordan page already reads, and narrower:
only files named as a reply attachment in the scenario JSON can be fetched, nothing else in S3.
"""

from __future__ import annotations

import base64
import io
import logging
import re
import zipfile
from xml.etree import ElementTree as ET

from fastapi import APIRouter, HTTPException, status

from app.services import attachments as attach_svc
from app.services.scenario_loader import get_questions

logger = logging.getLogger(__name__)
router = APIRouter()

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def configured_attachments() -> set[str]:
    names: set[str] = set()
    for sc in (get_questions().get("email") or []) + (get_questions().get("chat") or []):
        for f in ((sc.get("reply") or {}).get("attachments") or []):
            names.add(f)
    return names


def _text(el) -> str:
    out = []
    for n in el.iter():
        if n.tag == _W + "t":
            out.append(n.text or "")
        elif n.tag == _W + "tab":
            out.append("\t")
        elif n.tag in (_W + "br", _W + "cr"):
            out.append("\n")
    return "".join(out)


def parse_docx(data: bytes) -> list[dict]:
    """Headings, paragraphs and tables of a .docx, in order (no third-party dependency)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(_W + "body")
    blocks: list[dict] = []
    if body is None:
        return blocks
    for el in body:
        if el.tag == _W + "p":
            text = _text(el).strip()
            if not text:
                continue
            style = el.find(f"{_W}pPr/{_W}pStyle")
            sid = (style.get(_W + "val") if style is not None else "") or ""
            kind = "h" if re.match(r"(?i)^(heading|title)", sid) else "p"
            blocks.append({"type": kind, "text": text})
        elif el.tag == _W + "tbl":
            rows = []
            for tr in el.findall(_W + "tr"):
                rows.append([_text(tc).strip() for tc in tr.findall(_W + "tc")])
            if rows:
                blocks.append({"type": "table", "rows": rows})
    return blocks


@router.get("/api/v1/public/documents/{filename}")
def public_document(filename: str):
    if filename not in configured_attachments():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    try:
        data = attach_svc.get_attachment_bytes(filename)
    except (ValueError, RuntimeError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    try:
        blocks = parse_docx(data)
    except Exception:  # unreadable layout: the file can still be downloaded
        logger.exception("documents.parse_failed file=%s", filename)
        blocks = []
    return {
        "name": filename,
        "size": len(data),
        "blocks": blocks,
        "content_base64": base64.b64encode(data).decode("ascii"),
    }
