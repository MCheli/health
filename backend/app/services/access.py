"""Who may sign in, and whose data they may see.

- An owner (address in HEALTH_OWNER_EMAILS) sees all of their own data and manages it.
- Anyone else gets in only with an active Share from an owner, and sees only what its four
  switches allow, read-only. The AI's evidence for the mental parts is never shared.
- Removing a share or letting it expire ends access on the next request.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Share, User

ALL = {"physical_score": True, "physical_details": True, "mental_score": True, "mental_details": True}


def normalize_email(email: str) -> str:
    return email.strip().lower()


def is_owner_email(email: str) -> bool:
    return normalize_email(email) in settings.owner_emails


@dataclass(frozen=True)
class Access:
    owner_id: uuid.UUID
    owner_name: str
    is_self: bool
    physical_score: bool
    physical_details: bool
    mental_score: bool
    mental_details: bool

    def as_dict(self) -> dict:
        return {
            "owner_id": str(self.owner_id),
            "owner_name": self.owner_name,
            "is_self": self.is_self,
            "physical_score": self.physical_score,
            "physical_details": self.physical_details,
            "mental_score": self.mental_score,
            "mental_details": self.mental_details,
        }


def _active_share_filter(today: date):
    return or_(Share.expires_on.is_(None), Share.expires_on >= today)


async def may_sign_in(db: AsyncSession, email: str, today: date) -> bool:
    if is_owner_email(email):
        return True
    found = await db.scalar(
        select(Share.id).where(Share.email == normalize_email(email), _active_share_filter(today)).limit(1)
    )
    return found is not None


async def accesses_for(db: AsyncSession, user: User, today: date) -> list[Access]:
    """Every owner whose data this user may see, themselves first."""
    out: list[Access] = []
    if is_owner_email(user.email):
        out.append(Access(user.id, user.name or "You", True, **ALL))
    rows = await db.execute(
        select(Share, User)
        .join(User, User.id == Share.owner_id)
        .where(Share.email == normalize_email(user.email), _active_share_filter(today))
        .order_by(User.name)
    )
    for share, owner in rows.all():
        if owner.id == user.id or not is_owner_email(owner.email):
            continue
        if not any((share.physical_score, share.physical_details, share.mental_score, share.mental_details)):
            continue
        out.append(
            Access(
                owner.id,
                owner.name or "Owner",
                False,
                share.physical_score,
                share.physical_details,
                share.mental_score,
                share.mental_details,
            )
        )
    return out


async def access_for(db: AsyncSession, user: User, owner_id: uuid.UUID | None, today: date) -> Access | None:
    accesses = await accesses_for(db, user, today)
    if owner_id is None:
        return accesses[0] if accesses else None
    return next((a for a in accesses if a.owner_id == owner_id), None)
