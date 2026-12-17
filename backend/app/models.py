"""Database tables. Every health record carries an owner (a user who owns data here).

What is never stored, by design: message text, names of other people, transcript text,
camera images. The importer keeps counts only (app.importer).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


class User(Base):
    """Anyone who has signed in. Owners are listed in HEALTH_OWNER_EMAILS; everyone else gets in
    only through an active Share."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(200))
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True)
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Share(Base):
    """An owner lets one Google address see parts of their data, read-only."""

    __tablename__ = "shares"
    __table_args__ = (UniqueConstraint("owner_id", "email", name="uq_share_owner_email"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    note: Mapped[str | None] = mapped_column(String(200))
    physical_score: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    physical_details: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    mental_score: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    mental_details: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    expires_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Visit(Base):
    """A viewer opened one of an owner's pages (owners' own visits aren't logged)."""

    __tablename__ = "visits"
    __table_args__ = (Index("ix_visits_owner_at", "owner_id", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    viewer_email: Mapped[str] = mapped_column(String(320))
    page: Mapped[str] = mapped_column(String(100))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DailyMetric(Base):
    """One number per owner, day and metric (long format), e.g. steps, resting_hr, msg_people."""

    __tablename__ = "daily_metrics"

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    metric: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class BloodPressureReading(Base):
    __tablename__ = "bp_readings"
    __table_args__ = (UniqueConstraint("owner_id", "taken_at", "systolic", "diastolic", name="uq_bp_reading"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    systolic: Mapped[int] = mapped_column(Integer)
    diastolic: Mapped[int] = mapped_column(Integer)
    pulse: Mapped[int | None] = mapped_column(Integer)
    device: Mapped[str | None] = mapped_column(String(64))


class MoodEntry(Base):
    """Apple Health State of Mind (valence -1..+1), as Health Auto Export delivers it."""

    __tablename__ = "mood_entries"
    __table_args__ = (UniqueConstraint("owner_id", "taken_at", "kind", name="uq_mood_entry"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(32))  # daily_mood | momentary_emotion
    valence: Mapped[float] = mapped_column(Float)
    labels: Mapped[list] = mapped_column(JSONType, default=list)
    associations: Mapped[list] = mapped_column(JSONType, default=list)


class CheckIn(Base):
    """A WHO-5 check-in on the site: five answers 0-5; score = sum x 4 (0-100)."""

    __tablename__ = "checkins"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="who5")
    day: Mapped[date] = mapped_column(Date, index=True)
    answers: Mapped[list] = mapped_column(JSONType)
    score: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScoringConfig(Base):
    """A versioned scoring config per owner. Exactly one is active; proposals wait for the owner."""

    __tablename__ = "scoring_configs"
    __table_args__ = (UniqueConstraint("owner_id", "version", name="uq_config_version"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))  # active | retired | proposed | rejected
    config: Mapped[dict] = mapped_column(JSONType)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(64))  # "default", "owner", "mcp"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIRating(Base):
    """A nightly AI rating of a soft component (connection, home, engagement) against the rubric.
    Evidence is owner-only and must hold counts and kinds, never names or quotes."""

    __tablename__ = "ai_ratings"

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    component: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    evidence: Mapped[str] = mapped_column(Text, default="")
    rubric_version: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AIReview(Base):
    """The nightly summary and the bounded adjustments (clamped to the config's limit)."""

    __tablename__ = "ai_reviews"

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    physical_adjustment: Mapped[float] = mapped_column(Float, default=0.0)
    mental_adjustment: Mapped[float] = mapped_column(Float, default=0.0)
    reason: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DailyScore(Base):
    """The computed scores for one day, with the config version and every input behind them."""

    __tablename__ = "daily_scores"

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    config_version: Mapped[int] = mapped_column(Integer)
    physical: Mapped[float] = mapped_column(Float)
    mental: Mapped[float] = mapped_column(Float)
    physical_coverage: Mapped[float] = mapped_column(Float)
    mental_coverage: Mapped[float] = mapped_column(Float)
    detail: Mapped[dict] = mapped_column(JSONType)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ImportRun(Base):
    __tablename__ = "import_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="running")
    days_seen: Mapped[int] = mapped_column(Integer, default=0)
    metric_rows: Mapped[int] = mapped_column(Integer, default=0)
    stats: Mapped[dict] = mapped_column(JSONType, default=dict)
    error: Mapped[str | None] = mapped_column(Text)

    owner: Mapped[User] = relationship()
