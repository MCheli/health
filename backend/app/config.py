"""Application configuration from env (HEALTH_ prefix) and an optional .env file.

Nothing personal has a default here: the owner's address, profile and thresholds come from the
deployment's environment or the database at runtime.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


def _find_env_file() -> tuple[str, ...]:
    candidates: list[str] = [".env"]
    for parent in Path(__file__).resolve().parents:
        env_path = parent / ".env"
        if env_path.is_file():
            candidates.append(str(env_path))
            break
    return tuple(candidates)


# Defaults that are public in this repo. Production must override them.
DEV_JWT_SECRET = "dev-only-not-secret-change-me"
DEV_DB_PASSWORD = "changeme"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        env_prefix="HEALTH_",
        extra="ignore",
        case_sensitive=False,
    )

    ENV: str = "development"
    ENABLE_DOCS: bool | None = None

    DATABASE_URL: str = "postgresql+asyncpg://health:changeme@localhost:5432/health"

    JWT_SECRET: str = DEV_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_DAYS: int = 30
    COOKIE_SECURE: bool = False

    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    GOOGLE_REDIRECT_URI: str | None = None

    # Comma-separated Google addresses that own data here (each gets their own records). Set in
    # the deployment, never in this repo. Everyone else needs an owner's share (People page).
    OWNER_EMAILS: str = ""

    # Public origin (MCP issuer and resource), e.g. https://health.example.com.
    PUBLIC_URL: str | None = None
    MCP_ENABLED: bool = True

    ALLOWED_ORIGINS: str = "http://localhost:5173,http://localhost:8000"

    # Days are cut at local midnight in this zone (the raw files are local days too).
    TIMEZONE: str = "America/New_York"

    @field_validator("ENABLE_DOCS", "GOOGLE_REDIRECT_URI", "PUBLIC_URL", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        return None if v in ("", None) else v

    @property
    def allowed_origins_list(self) -> list[str]:
        return [s.strip() for s in self.ALLOWED_ORIGINS.split(",") if s.strip()]

    @property
    def owner_emails(self) -> frozenset[str]:
        return frozenset(e.strip().lower() for e in self.OWNER_EMAILS.split(",") if e.strip())

    @property
    def is_production(self) -> bool:
        return self.ENV.lower() == "production"

    @property
    def docs_enabled(self) -> bool:
        if self.ENABLE_DOCS is None:
            return not self.is_production
        return self.ENABLE_DOCS

    @property
    def sync_database_url(self) -> str:
        """The same database for synchronous callers (the MCP OAuth store) via psycopg."""
        return self.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)


def check_production_settings(s: Settings) -> list[str]:
    """Errors that stop a production start (the defaults above are public)."""
    if not s.is_production:
        return []
    errors = []
    if s.JWT_SECRET in (DEV_JWT_SECRET, "") or len(s.JWT_SECRET) < 32:
        errors.append("HEALTH_JWT_SECRET is the default or shorter than 32 characters.")
    if make_url(s.DATABASE_URL).password == DEV_DB_PASSWORD:
        errors.append("HEALTH_DATABASE_URL uses the default database password.")
    if not s.COOKIE_SECURE:
        errors.append("HEALTH_COOKIE_SECURE must be true in production.")
    if not s.owner_emails:
        errors.append("HEALTH_OWNER_EMAILS is empty: nobody could sign in.")
    return errors


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
