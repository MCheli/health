"""The MCP connector at /mcp for Claude's nightly review: owner-level, its own OAuth.

Sign-in is the vendored mcp_oauth module (app/vendor/mcp_oauth, from MCheli/mcp-oauth; never edit
the copy): claude.ai registers, the owner signs in with Google through this app's callback, and
only addresses in HEALTH_OWNER_EMAILS get a token (viewers never do). Tokens live in the app's
database under the prefix "mcp_oauth_".

Tools read the owner's components and data, write the AI-rated parts (connection, home,
engagement) and the nightly summary with its bounded adjustment, and may *propose* a scoring
config change. Only the owner saves one, on the Settings page.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import date, timedelta

from fastapi import FastAPI
from mcp.server.mcpserver import MCPServer
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.db.session import AsyncSessionLocal
from app.models import AIRating, AIReview, DailyMetric, DailyScore, ImportRun, User
from app.scoring import ConfigError
from app.services import configs, scores
from app.services.access import is_owner_email, normalize_email

logger = logging.getLogger("health.mcp")

TABLE_PREFIX = "mcp_oauth_"
GOOGLE_CALLBACK_PATH = "/api/auth/google/callback"
AI_COMPONENTS = ("connection", "home", "engagement")
MAX_EVIDENCE = 600
MAX_RANGE_DAYS = 120

INSTRUCTIONS = (
    "Health dashboard (owner only). Scores describe trends in the owner's own data; they are "
    "not a diagnosis. Read with health_overview / health_day / health_range, rate the soft "
    "components with health_rate against the rubric (health_rubric), write the nightly summary "
    "and a bounded adjustment with health_review. Evidence and summaries must never contain "
    "names of other people, quotes from messages or transcripts, or addresses: counts and kinds "
    "only. health_propose_config only proposes; the owner accepts it on the Settings page."
)


def is_allowed(email: str) -> bool:
    return is_owner_email(email)


def state_secret() -> str:
    """mcp_oauth's signing secret, derived from the JWT secret (never the same value)."""
    return hashlib.sha256(("health-mcp-oauth:" + settings.JWT_SECRET).encode()).hexdigest()


async def _owner(db) -> User:
    from app.vendor.mcp_oauth import current_email

    email = normalize_email(current_email())
    if not is_owner_email(email):
        raise PermissionError("owner only")
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email)
        db.add(user)
        await db.flush()
    return user


def _day(value: str | None) -> date:
    return date.fromisoformat(value) if value else date.today()


def build_server() -> MCPServer:
    server = MCPServer("health", instructions=INSTRUCTIONS)

    async def health_overview(day: str | None = None) -> dict:
        """Scores, coverage and components for one day (default: the latest scored day)."""
        async with AsyncSessionLocal() as db:
            owner = await _owner(db)
            q = select(DailyScore).where(DailyScore.owner_id == owner.id)
            q = q.where(DailyScore.day == _day(day)) if day else q.order_by(DailyScore.day.desc()).limit(1)
            row = await db.scalar(q)
            if row is None:
                return {"day": day, "scored": False}
            history = await scores.score_history(db, owner.id, row.day - timedelta(days=120))
            return {
                "day": row.day.isoformat(),
                "config_version": row.config_version,
                "physical": {
                    **scores.summarize(history, "physical", row.day),
                    "value": row.physical,
                    "coverage": row.physical_coverage,
                },
                "mental": {
                    **scores.summarize(history, "mental", row.day),
                    "value": row.mental,
                    "coverage": row.mental_coverage,
                },
                "detail": row.detail,
            }

    async def health_day(day: str) -> dict:
        """Every imported number for one day (counts only for messages and transcripts), plus
        the AI ratings and review already stored for it."""
        async with AsyncSessionLocal() as db:
            owner = await _owner(db)
            d = _day(day)
            metrics = await db.execute(
                select(DailyMetric.metric, DailyMetric.value, DailyMetric.source).where(
                    DailyMetric.owner_id == owner.id, DailyMetric.day == d
                )
            )
            ratings = await db.scalars(select(AIRating).where(AIRating.owner_id == owner.id, AIRating.day == d))
            review = await db.scalar(select(AIReview).where(AIReview.owner_id == owner.id, AIReview.day == d))
            return {
                "day": d.isoformat(),
                "metrics": {m: {"value": v, "source": s} for m, v, s in metrics},
                "ai_ratings": {r.component: {"value": r.value, "evidence": r.evidence} for r in ratings},
                "review": (
                    None
                    if review is None
                    else {
                        "summary": review.summary,
                        "physical_adjustment": review.physical_adjustment,
                        "mental_adjustment": review.mental_adjustment,
                        "reason": review.reason,
                    }
                ),
            }

    async def health_range(start: str, end: str, metrics: list[str] | None = None) -> dict:
        """Daily values of the named metrics (all if none) from start to end (max 120 days)."""
        s, e = _day(start), _day(end)
        if e < s or (e - s).days > MAX_RANGE_DAYS:
            raise ValueError(f"range must be 0..{MAX_RANGE_DAYS} days")
        async with AsyncSessionLocal() as db:
            owner = await _owner(db)
            q = select(DailyMetric.day, DailyMetric.metric, DailyMetric.value).where(
                DailyMetric.owner_id == owner.id, DailyMetric.day >= s, DailyMetric.day <= e
            )
            if metrics:
                q = q.where(DailyMetric.metric.in_(metrics))
            out: dict[str, dict[str, float]] = {}
            for d, m, v in await db.execute(q.order_by(DailyMetric.day)):
                out.setdefault(m, {})[d.isoformat()] = v
            return {"start": s.isoformat(), "end": e.isoformat(), "metrics": out}

    async def health_rubric() -> dict:
        """The active config's rubrics for the AI-rated parts, its version and the adjustment limit."""
        async with AsyncSessionLocal() as db:
            owner = await _owner(db)
            cfg = await configs.active_config(db, owner.id)
            await db.commit()
            return {
                "config_version": cfg.version,
                "rubric_version": cfg.config.get("rubric_version"),
                "rubrics": cfg.config.get("rubrics", {}),
                "ai_adjust_limit": cfg.config.get("ai_adjust_limit", 5),
            }

    async def health_rate(day: str, component: str, value: float, evidence: str, model: str) -> dict:
        """Store the AI rating (0-100) of connection, home or engagement for a day, with short
        evidence (counts and kinds only, no names or quotes), then recompute from that day."""
        if component not in AI_COMPONENTS:
            raise ValueError(f"component must be one of {AI_COMPONENTS}")
        if not 0 <= value <= 100:
            raise ValueError("value must be 0-100")
        d = _day(day)
        async with AsyncSessionLocal() as db:
            owner = await _owner(db)
            cfg = await configs.active_config(db, owner.id)
            stmt = insert(AIRating).values(
                owner_id=owner.id,
                day=d,
                component=component,
                value=float(value),
                evidence=evidence.strip()[:MAX_EVIDENCE],
                rubric_version=str(cfg.config.get("rubric_version", ""))[:32],
                model=model[:64],
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=[AIRating.owner_id, AIRating.day, AIRating.component],
                set_={k: stmt.excluded[k] for k in ("value", "evidence", "rubric_version", "model")},
            )
            await db.execute(stmt)
            days = await scores.recompute(db, owner.id, d, max(d, date.today()))
            await db.commit()
            return {"stored": True, "recomputed_days": days}

    async def health_review(
        day: str, summary: str, physical_adjustment: float, mental_adjustment: float, reason: str, model: str
    ) -> dict:
        """Store the nightly summary (3-5 sentences) and the AI's adjustment of each score,
        clamped to the config's limit (default +/-5), with the reason. Recomputes that day on."""
        d = _day(day)
        async with AsyncSessionLocal() as db:
            owner = await _owner(db)
            cfg = await configs.active_config(db, owner.id)
            limit = float(cfg.config.get("ai_adjust_limit", 5))
            pa = max(-limit, min(limit, float(physical_adjustment)))
            ma = max(-limit, min(limit, float(mental_adjustment)))
            stmt = insert(AIReview).values(
                owner_id=owner.id, day=d, summary=summary.strip()[:2000], physical_adjustment=pa,
                mental_adjustment=ma, reason=reason.strip()[:1000], model=model[:64],
            )  # fmt: skip
            stmt = stmt.on_conflict_do_update(
                index_elements=[AIReview.owner_id, AIReview.day],
                set_={
                    k: stmt.excluded[k]
                    for k in ("summary", "physical_adjustment", "mental_adjustment", "reason", "model")
                },
            )
            await db.execute(stmt)
            days = await scores.recompute(db, owner.id, d, max(d, date.today()))
            await db.commit()
            return {"stored": True, "physical_adjustment": pa, "mental_adjustment": ma, "recomputed_days": days}

    async def health_propose_config(config: dict, note: str) -> dict:
        """Propose a new scoring config (whole config object, as health_rubric's version uses).
        It is not used until the owner accepts it on the Settings page."""
        async with AsyncSessionLocal() as db:
            owner = await _owner(db)
            try:
                row = await configs.propose(db, owner.id, config, note)
            except ConfigError as exc:
                return {"proposed": False, "error": str(exc)}
            await db.commit()
            return {"proposed": True, "version": row.version}

    async def health_import_status() -> dict:
        """The last import run: when, status and counts (no values)."""
        async with AsyncSessionLocal() as db:
            owner = await _owner(db)
            run = await db.scalar(
                select(ImportRun).where(ImportRun.owner_id == owner.id).order_by(ImportRun.id.desc()).limit(1)
            )
            if run is None:
                return {"imported": False}
            return {
                "started_at": run.started_at.isoformat(),
                "finished_at": run.finished_at.isoformat() if run.finished_at else None,
                "status": run.status,
                "stats": run.stats,
            }

    from mcp.types import ToolAnnotations

    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    for fn in (health_overview, health_day, health_range, health_rubric, health_import_status):
        server.add_tool(fn, annotations=read_only)
    for fn in (health_rate, health_review, health_propose_config):
        server.add_tool(fn, annotations=write)
    return server


def public_url() -> str | None:
    if settings.PUBLIC_URL:
        return settings.PUBLIC_URL.rstrip("/")
    return None if settings.is_production else "http://localhost:8000"


def mount_connector(app: FastAPI):
    """Mount /mcp and its authorization server in front of the app's routes, or log why not."""
    if not settings.MCP_ENABLED:
        logger.info("MCP connector off (HEALTH_MCP_ENABLED=false).")
        return None
    base = public_url()
    if base is None:
        logger.warning("MCP connector off: HEALTH_PUBLIC_URL is unset in production.")
        return None
    from app.vendor.mcp_oauth import OAuthConfig, OAuthStore, mount_mcp

    if not (settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET):
        logger.warning("MCP connector: Google OAuth is not configured, so nobody can sign in to it yet.")
    config = OAuthConfig(
        app_name="Health dashboard",
        public_base_url=base,
        google_client_id=settings.GOOGLE_CLIENT_ID or "",
        google_client_secret=settings.GOOGLE_CLIENT_SECRET or "",
        google_redirect_uri=settings.GOOGLE_REDIRECT_URI or base + GOOGLE_CALLBACK_PATH,
        state_secret=state_secret(),
        is_allowed=is_allowed,
        scope="health",
        token_prefix="hlmcp",
    )
    engine = create_engine(settings.sync_database_url, pool_pre_ping=True)
    store = OAuthStore(engine, table_prefix=TABLE_PREFIX)
    return mount_mcp(app, build_server(), config, store, create_tables=False)
