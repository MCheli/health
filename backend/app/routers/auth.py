"""Google sign-in (allowlist only), sign-out, and who am I."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.cookies import clear_session_cookie, read_session_cookie, set_session_cookie
from app.core.oauth import is_google_configured, oauth_client
from app.core.security import create_session_token
from app.db.session import get_db
from app.dependencies import get_current_user, local_today, user_from_cookie
from app.models import User, utcnow
from app.services.access import accesses_for, is_owner_email, may_sign_in, normalize_email

logger = logging.getLogger("health.auth")

router = APIRouter()


@router.get("/config")
async def auth_config() -> dict:
    return {"google_configured": is_google_configured()}


@router.get("/google/login")
async def google_login(request: Request):
    oauth = oauth_client()
    if oauth is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google sign-in is not configured.")
    redirect_uri = settings.GOOGLE_REDIRECT_URI or str(request.url_for("google_callback"))
    return await oauth.google.authorize_redirect(request, redirect_uri)


def _sign_in_failed(reason: str) -> RedirectResponse:
    return RedirectResponse(url=f"/login?error={reason}", status_code=status.HTTP_302_FOUND)


@router.get("/google/callback", name="google_callback")
async def google_callback(request: Request, db: AsyncSession = Depends(get_db)):
    """Exchange the code; only an owner or an address with an active share gets a session.
    An MCP connector's sign-in (Claude) is finished by the vendored mcp_oauth module first."""
    from app.vendor.mcp_oauth import handle_google_callback_if_mcp

    if (mcp_response := await handle_google_callback_if_mcp(request)) is not None:
        return mcp_response
    oauth = oauth_client()
    if oauth is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google sign-in is not configured")
    try:
        token = await oauth.google.authorize_access_token(request)
    except Exception as exc:  # noqa: BLE001 - Authlib raises various subclasses
        if await user_from_cookie(db, read_session_cookie(request)) is not None:
            return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
        logger.warning("Google code exchange failed: %s", type(exc).__name__)
        return _sign_in_failed("google")

    info = token.get("userinfo") or (await oauth.google.userinfo(token=token)) or {}
    sub, email = info.get("sub"), info.get("email")
    if not sub or not email:
        return _sign_in_failed("google")
    if info.get("email_verified") not in (True, "true"):
        return _sign_in_failed("unverified")
    email = normalize_email(email)
    if not await may_sign_in(db, email, local_today()):
        logger.info("Sign-in refused: address not on the allowlist")
        return _sign_in_failed("not_allowed")

    user = await db.scalar(select(User).where(User.google_sub == sub))
    if user is None:
        user = await db.scalar(select(User).where(User.email == email))
        if user is not None and user.google_sub and user.google_sub != sub:
            return _sign_in_failed("google")
    if user is None:
        user = User(email=email, google_sub=sub)
        db.add(user)
    user.google_sub = sub
    user.email = email
    user.name = info.get("name") or user.name
    user.last_login_at = utcnow()
    await db.flush()

    redirect = RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    set_session_cookie(redirect, create_session_token(user.id, user.session_version or 0))
    return redirect


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    """Sign out everywhere: every session cookie issued to this user stops working."""
    user = await user_from_cookie(db, read_session_cookie(request))
    if user is not None:
        user.session_version = (user.session_version or 0) + 1
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response)
    return response


@router.get("/me")
async def me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    accesses = await accesses_for(db, user, local_today())
    return {
        "email": user.email,
        "name": user.name,
        "is_owner": is_owner_email(user.email),
        "access": [a.as_dict() for a in accesses],
    }
