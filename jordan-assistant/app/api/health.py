from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()


@router.get("/health/live")
def liveness():
    return {"status": "ok"}


@router.get("/health/ready")
def readiness():
    # Minimal check — avoids leaking internal state
    return {"status": "ready"}
