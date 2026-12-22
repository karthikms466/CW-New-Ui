"""FastAPI application — inbox API only.

Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import approvals, documents, health, inbox, signoff, webhooks
from app.config import settings

app = FastAPI(
    title="Jordan Assistant Inbox API",
    version="1.0.0",
    docs_url="/docs" if settings.app_env != "prod" else None,
)

_allowed_origins = [
    o.strip()
    for o in settings.inbox_allowed_origin.split(",")
    if o.strip()
] + ["http://localhost:5173"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(health.router)
app.include_router(inbox.router)
app.include_router(documents.router)
app.include_router(approvals.router)
app.include_router(webhooks.router)
app.include_router(signoff.router)
