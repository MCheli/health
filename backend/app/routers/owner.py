"""Owner-only routes: the WHO-5 check-in, People (allowlist, sharing, visit log), Settings
(the versioned scoring config) and recomputing scores."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import local_today, require_owner
from app.models import CheckIn, ScoringConfig, Share, User, Visit
from app.scoring import ConfigError, default_config
from app.services import configs, scores
from app.services.access import is_owner_email, normalize_email

router = APIRouter()

# WHO-5 Well-Being Index (WHO, 1998). CC BY-NC-SA 3.0 IGO. Over the last two weeks...
WHO5_ITEMS = [
    "I have felt cheerful and in good spirits",
    "I have felt calm and relaxed",
    "I have felt active and vigorous",
    "I woke up feeling fresh and rested",
    "My daily life has been filled with things that interest me",
]
WHO5_SCALE = [
    "At no time",
    "Some of the time",
    "Less than half of the time",
    "More than half of the time",
    "Most of the time",
    "All of the time",
]


# ------------------------------------------------------------------ check-in


class CheckInIn(BaseModel):
    answers: Annotated[list[Annotated[int, Field(ge=0, le=5)]], Field(min_length=5, max_length=5)]
    day: date | None = None


@router.get("/checkins")
async def list_checkins(user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)) -> dict:
    rows = await db.scalars(select(CheckIn).where(CheckIn.owner_id == user.id).order_by(CheckIn.day.desc()).limit(52))
    items = [{"id": c.id, "day": c.day.isoformat(), "score": c.score, "answers": c.answers} for c in rows]
    last = date.fromisoformat(items[0]["day"]) if items else None
    today = local_today()
    return {
        "items": items,
        "who5": {"items": WHO5_ITEMS, "scale": WHO5_SCALE},
        "due": last is None or (today - last).days >= 7,
        "today": today.isoformat(),
    }


@router.post("/checkins", status_code=status.HTTP_201_CREATED)
async def add_checkin(body: CheckInIn, user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)) -> dict:
    today = local_today()
    day = body.day or today
    if day > today or day < today - timedelta(days=14):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A check-in is for today or the last two weeks")
    score = sum(body.answers) * 4
    row = CheckIn(owner_id=user.id, kind="who5", day=day, answers=body.answers, score=score)
    db.add(row)
    await db.flush()
    await scores.recompute(db, user.id, day, today)
    return {"id": row.id, "day": day.isoformat(), "score": score}


# ------------------------------------------------------------------ people


class ShareIn(BaseModel):
    email: EmailStr
    note: str | None = Field(default=None, max_length=200)
    physical_score: bool = False
    physical_details: bool = False
    mental_score: bool = False
    mental_details: bool = False
    expires_on: date | None = None


class SharePatch(BaseModel):
    note: str | None = Field(default=None, max_length=200)
    physical_score: bool | None = None
    physical_details: bool | None = None
    mental_score: bool | None = None
    mental_details: bool | None = None
    expires_on: date | None = None
    clear_expiry: bool = False


def share_json(s: Share, today: date) -> dict:
    return {
        "id": str(s.id),
        "email": s.email,
        "note": s.note,
        "physical_score": s.physical_score,
        "physical_details": s.physical_details,
        "mental_score": s.mental_score,
        "mental_details": s.mental_details,
        "expires_on": s.expires_on.isoformat() if s.expires_on else None,
        "expired": bool(s.expires_on and s.expires_on < today),
        "created_at": s.created_at.isoformat(),
    }


async def _end_sessions(db: AsyncSession, email: str) -> None:
    """Sign the person out everywhere (their cookies stop working at once)."""
    if is_owner_email(email):
        return
    await db.execute(
        update(User).where(User.email == normalize_email(email)).values(session_version=User.session_version + 1)
    )


async def _get_share(db: AsyncSession, owner: User, share_id: uuid.UUID) -> Share:
    share = await db.scalar(select(Share).where(Share.id == share_id, Share.owner_id == owner.id))
    if share is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such person")
    return share


@router.get("/people")
async def list_people(user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)) -> dict:
    today = local_today()
    rows = await db.scalars(select(Share).where(Share.owner_id == user.id).order_by(Share.email))
    return {"owner_email": user.email, "people": [share_json(s, today) for s in rows]}


@router.post("/people", status_code=status.HTTP_201_CREATED)
async def add_person(body: ShareIn, user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)) -> dict:
    email = normalize_email(str(body.email))
    if email == user.email:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That's you")
    if await db.scalar(select(Share.id).where(Share.owner_id == user.id, Share.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Already on the list")
    share = Share(owner_id=user.id, **{**body.model_dump(), "email": email})
    db.add(share)
    await db.flush()
    return share_json(share, local_today())


@router.patch("/people/{share_id}")
async def edit_person(
    share_id: uuid.UUID, body: SharePatch, user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)
) -> dict:
    share = await _get_share(db, user, share_id)
    data = body.model_dump(exclude_unset=True)
    clear = data.pop("clear_expiry", False)
    narrowed = False
    for key, value in data.items():
        if value is None and key != "note":
            continue
        if (
            key in ("physical_score", "physical_details", "mental_score", "mental_details")
            and getattr(share, key)
            and not value
        ):
            narrowed = True
        setattr(share, key, value)
    if clear:
        share.expires_on = None
    if share.expires_on and share.expires_on < local_today():
        narrowed = True
    if narrowed:
        await _end_sessions(db, share.email)
    await db.flush()
    return share_json(share, local_today())


@router.delete("/people/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_person(share_id: uuid.UUID, user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    share = await _get_share(db, user, share_id)
    email = share.email
    await db.delete(share)
    await _end_sessions(db, email)


@router.get("/people/visits")
async def visits(
    limit: int = Query(default=200, ge=1, le=1000),
    user: User = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = await db.scalars(select(Visit).where(Visit.owner_id == user.id).order_by(Visit.at.desc()).limit(limit))
    return {"visits": [{"email": v.viewer_email, "page": v.page, "at": v.at.isoformat()} for v in rows]}


# ------------------------------------------------------------------ settings


class ConfigIn(BaseModel):
    config: dict
    note: str = Field(min_length=3, max_length=2000)
    recompute: bool = True


def config_json(c: ScoringConfig) -> dict:
    return {
        "version": c.version,
        "status": c.status,
        "note": c.note,
        "created_by": c.created_by,
        "created_at": c.created_at.isoformat(),
        "activated_at": c.activated_at.isoformat() if c.activated_at else None,
        "config": c.config,
    }


@router.get("/settings/config")
async def get_config(user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)) -> dict:
    active = await configs.active_config(db, user.id)
    rows = await configs.history(db, user.id)
    return {
        "active": config_json(active),
        "history": [{k: v for k, v in config_json(c).items() if k != "config"} for c in rows],
        "proposals": [config_json(c) for c in rows if c.status == "proposed"],
        "default": default_config(),
    }


async def _recompute_all(db: AsyncSession, owner_id: uuid.UUID) -> int:
    return await scores.recompute_all(db, owner_id, local_today())


@router.post("/settings/config", status_code=status.HTTP_201_CREATED)
async def save_config(body: ConfigIn, user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)) -> dict:
    try:
        row = await configs.save_new_version(db, user.id, body.config, body.note)
    except ConfigError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    days = await _recompute_all(db, user.id) if body.recompute else 0
    return {**config_json(row), "recomputed_days": days}


@router.post("/settings/proposals/{version}/accept")
async def accept(version: int, user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)) -> dict:
    row = await configs.accept_proposal(db, user.id, version)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such proposal")
    days = await _recompute_all(db, user.id)
    return {**config_json(row), "recomputed_days": days}


@router.post("/settings/proposals/{version}/reject", status_code=status.HTTP_204_NO_CONTENT)
async def reject(version: int, user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    if not await configs.reject_proposal(db, user.id, version):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such proposal")


@router.post("/settings/recompute")
async def recompute(user: User = Depends(require_owner), db: AsyncSession = Depends(get_db)) -> dict:
    return {"recomputed_days": await _recompute_all(db, user.id)}
