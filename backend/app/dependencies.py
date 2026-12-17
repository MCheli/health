"""FastAPI dependencies: the signed-in user, whose data a request is about, owner-only routes."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.cookies import read_session_cookie, set_session_cookie
from app.core.security import create_session_token, decode_session_token, needs_refresh
from app.db.session import get_db
from app.models import User, Visit
from app.services.access import Access, access_for, is_owner_email, may_sign_in


def local_today() -> date:
    return datetime.now(ZoneInfo(settings.TIMEZONE)).date()


async def user_from_cookie(db: AsyncSession, raw: str | None) -> User | None:
    token = decode_session_token(raw) if raw else None
    if token is None:
        return None
    user = await db.scalar(select(User).where(User.id == token.user_id))
    if user is None or token.session_version != (user.session_version or 0):
        return None
    return user


async def get_current_user(request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> User:
    raw = read_session_cookie(request)
    user = await user_from_cookie(db, raw)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    # Removing someone from the People page (or their end date passing) ends access at once.
    if not await may_sign_in(db, user.email, local_today()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No access")
    token = decode_session_token(raw)
    if token is not None and needs_refresh(token):
        set_session_cookie(response, create_session_token(user.id, user.session_version or 0))
    return user


async def require_owner(user: User = Depends(get_current_user)) -> User:
    if not is_owner_email(user.email):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can do that")
    return user


async def get_access(
    owner: uuid.UUID | None = Query(default=None, description="Whose data (default: your own, or the first shared)"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Access:
    access = await access_for(db, user, owner, local_today())
    if access is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Nothing shared with you")
    return access


async def log_visit(db: AsyncSession, access: Access, user: User, page: str) -> None:
    if not access.is_self:
        db.add(Visit(owner_id=access.owner_id, viewer_email=user.email, page=page[:100]))
