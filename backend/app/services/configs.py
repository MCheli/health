"""The versioned scoring config per owner: the active one, new versions and proposals."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ScoringConfig, utcnow
from app.scoring import default_config, validate_config


async def active_config(db: AsyncSession, owner_id: uuid.UUID) -> ScoringConfig:
    """The owner's active config; version 1 (the repo default) is created on first use."""
    row = await db.scalar(
        select(ScoringConfig).where(ScoringConfig.owner_id == owner_id, ScoringConfig.status == "active")
    )
    if row is None:
        row = ScoringConfig(
            owner_id=owner_id,
            version=1,
            status="active",
            config=default_config(),
            note="Default from published references",
            created_by="default",
            activated_at=utcnow(),
        )
        db.add(row)
        await db.flush()
    return row


async def _next_version(db: AsyncSession, owner_id: uuid.UUID) -> int:
    top = await db.scalar(select(func.max(ScoringConfig.version)).where(ScoringConfig.owner_id == owner_id))
    return (top or 0) + 1


async def save_new_version(
    db: AsyncSession, owner_id: uuid.UUID, config: dict, note: str, created_by: str = "owner"
) -> ScoringConfig:
    """Validate, retire the active version and activate the new one."""
    validate_config(config)
    current = await active_config(db, owner_id)
    current.status = "retired"
    await db.flush()
    row = ScoringConfig(
        owner_id=owner_id,
        version=await _next_version(db, owner_id),
        status="active",
        config=config,
        note=note.strip()[:2000],
        created_by=created_by,
        activated_at=utcnow(),
    )
    db.add(row)
    await db.flush()
    return row


async def propose(db: AsyncSession, owner_id: uuid.UUID, config: dict, note: str) -> ScoringConfig:
    """A proposal (from Claude over MCP): stored, not active, until the owner accepts it."""
    validate_config(config)
    await active_config(db, owner_id)
    row = ScoringConfig(
        owner_id=owner_id,
        version=await _next_version(db, owner_id),
        status="proposed",
        config=config,
        note=note.strip()[:2000],
        created_by="mcp",
    )
    db.add(row)
    await db.flush()
    return row


async def accept_proposal(db: AsyncSession, owner_id: uuid.UUID, version: int) -> ScoringConfig | None:
    row = await db.scalar(
        select(ScoringConfig).where(
            ScoringConfig.owner_id == owner_id,
            ScoringConfig.version == version,
            ScoringConfig.status == "proposed",
        )
    )
    if row is None:
        return None
    current = await active_config(db, owner_id)
    current.status = "retired"
    await db.flush()
    row.status = "active"
    row.activated_at = utcnow()
    await db.flush()
    return row


async def reject_proposal(db: AsyncSession, owner_id: uuid.UUID, version: int) -> bool:
    row = await db.scalar(
        select(ScoringConfig).where(
            ScoringConfig.owner_id == owner_id,
            ScoringConfig.version == version,
            ScoringConfig.status == "proposed",
        )
    )
    if row is None:
        return False
    row.status = "rejected"
    return True


async def history(db: AsyncSession, owner_id: uuid.UUID) -> list[ScoringConfig]:
    return list(
        await db.scalars(
            select(ScoringConfig).where(ScoringConfig.owner_id == owner_id).order_by(ScoringConfig.version.desc())
        )
    )
