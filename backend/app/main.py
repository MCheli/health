"""FastAPI application: /api, the MCP connector and the built Vue app."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import check_production_settings, settings
from app.core.headers import SecurityHeadersMiddleware
from app.db.session import engine
from app.mcp.server import mount_connector
from app.routers import auth, data, health, owner

logger = logging.getLogger("health")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s :: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    errors = check_production_settings(settings)
    if errors:  # fail closed: refuse to serve with public defaults
        for error in errors:
            logger.error("INSECURE PRODUCTION SETTING: %s", error)
        raise RuntimeError("FATAL: insecure production settings: " + " ".join(errors))
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(
    title="Health dashboard",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/docs" if settings.docs_enabled else None,
    openapi_url="/api/openapi.json" if settings.docs_enabled else None,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Authlib keeps the OAuth state across the Google round trip in this signed cookie.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.JWT_SECRET,
    session_cookie="health_oauth_state",
    https_only=settings.COOKIE_SECURE,
    same_site="lax",
)
app.add_middleware(SecurityHeadersMiddleware)


@app.exception_handler(Exception)
async def _unhandled(_request: Request, exc: Exception):
    logger.exception("Unhandled error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.include_router(health.router, prefix="/api", tags=["health"])
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(data.router, prefix="/api", tags=["data"])
app.include_router(owner.router, prefix="/api", tags=["owner"])

# /mcp, the OAuth metadata, /register, /authorize, /token, /revoke and /consent go in front of
# everything, and before the SPA catch-all below is declared.
mount_connector(app)

ROBOTS_TXT = "User-agent: *\nDisallow: /\n"


@app.get("/robots.txt", include_in_schema=False)
async def robots_txt():
    return PlainTextResponse(ROBOTS_TXT)


# The built frontend (copied to /app/static by the Dockerfile; HEALTH_STATIC_DIR in dev).
STATIC_DIR = Path(os.environ.get("HEALTH_STATIC_DIR", "/app/static"))
NO_CACHE = {"Cache-Control": "no-cache"}
IMMUTABLE = "public, max-age=31536000, immutable"


def static_index(static_dir: Path) -> dict[str, Path]:
    """Every file under static_dir by URL path, built once: a request path is only ever a lookup
    key, never part of a filesystem path."""
    root = static_dir.resolve()
    files: dict[str, Path] = {}
    for path in sorted(root.rglob("*")):
        target = path.resolve()
        if path.is_file() and target.is_relative_to(root):
            files[path.relative_to(root).as_posix()] = target
    return files


class HashedAssets(StaticFiles):
    """Vite's /assets output: every file name carries a content hash, so cache it for good."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            response.headers["Cache-Control"] = IMMUTABLE
        return response


if (STATIC_DIR / "index.html").exists():
    if (STATIC_DIR / "assets").exists():
        app.mount("/assets", HashedAssets(directory=STATIC_DIR / "assets"), name="assets")
    STATIC_FILES = static_index(STATIC_DIR)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = STATIC_FILES.get(full_path)
        if candidate is not None:
            headers = NO_CACHE if full_path.endswith((".html", ".webmanifest")) else {}
            return FileResponse(candidate, headers=headers)
        return FileResponse(STATIC_DIR / "index.html", headers=NO_CACHE)

else:
    logger.info("Static dir %s missing; SPA not mounted (dev mode).", STATIC_DIR)
