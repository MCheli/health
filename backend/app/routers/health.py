"""Liveness for the kubelet and Uptime Kuma."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health() -> dict:
    """The process answers. Touches no database."""
    return {"status": "ok"}
