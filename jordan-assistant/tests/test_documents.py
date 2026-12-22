"""The inbox opens Jordan's attached Word documents in the app."""

from __future__ import annotations

import base64
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DOC_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:document {W}><w:body>
<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Committee note</w:t></w:r></w:p>
<w:p><w:r><w:t>Dunmoor East </w:t></w:r><w:r><w:t>Filter Media Renewal</w:t></w:r></w:p>
<w:p/>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Forecast</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>$1.2M</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
</w:body></w:document>"""


def make_docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", DOC_XML)
    return buf.getvalue()


@pytest.fixture
def client(s3, questions, monkeypatch):
    import app.api.documents as documents
    monkeypatch.setattr(documents, "get_questions", lambda: questions)
    from app.main import app
    return TestClient(app)


def test_opens_the_attached_document(client, s3):
    data = make_docx()
    s3.add_attachment("Committee_note_Dunmoor_East_Filter_Media_Renewal.docx", data)
    r = client.get("/api/v1/public/documents/Committee_note_Dunmoor_East_Filter_Media_Renewal.docx")
    assert r.status_code == 200
    body = r.json()
    assert body["blocks"] == [
        {"type": "h", "text": "Committee note"},
        {"type": "p", "text": "Dunmoor East Filter Media Renewal"},
        {"type": "table", "rows": [["Forecast", "$1.2M"]]},
    ]
    assert base64.b64decode(body["content_base64"]) == data   # the real file, for Download


def test_unreadable_file_still_downloads(client, s3):
    s3.add_attachment("WIN_budget_revision_request_Kestrel_Valley.docx", b"not a zip")
    body = client.get("/api/v1/public/documents/WIN_budget_revision_request_Kestrel_Valley.docx").json()
    assert body["blocks"] == [] and body["size"] == 9


@pytest.mark.parametrize("name", ["secret.docx", "..%2Fstate%2Fx.docx", "history.json"])
def test_only_configured_documents_are_served(client, s3, name):
    s3.add_attachment("secret.docx", make_docx())
    assert client.get(f"/api/v1/public/documents/{name}").status_code == 404


def test_missing_configured_document_is_404(client):
    assert client.get("/api/v1/public/documents/Committee_note_Dunmoor_East_Filter_Media_Renewal.docx").status_code == 404
