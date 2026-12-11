from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import (
    AnalysisStatus,
    RecordingSource,
    RecordingStatus,
    SessionSource,
)
from app.models.base import Base, TimestampMixin, new_id, utcnow


class GameSession(Base, TimestampMixin):
    __tablename__ = "game_session"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("sess")
    )
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[str | None] = mapped_column(
        ForeignKey("device.id", ondelete="SET NULL")
    )
    game_mode: Mapped[str] = mapped_column(String(48), default="BATTLEGROUNDS", nullable=False)
    started_at: Mapped[datetime] = mapped_column(nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column()
    result_rank: Mapped[int | None] = mapped_column(Integer)
    hero_id: Mapped[str | None] = mapped_column(String(64))
    hero_name: Mapped[str | None] = mapped_column(String(120))
    game_build: Mapped[str | None] = mapped_column(String(64))
    recording_status: Mapped[str] = mapped_column(
        String(32), default=RecordingStatus.PENDING.value, nullable=False
    )
    analysis_status: Mapped[str] = mapped_column(
        String(32), default=AnalysisStatus.PENDING.value, nullable=False
    )
    highlight_score: Mapped[float | None] = mapped_column(Float)
    summary_json: Mapped[dict[str, Any] | None] = mapped_column()
    log_path: Mapped[str | None] = mapped_column(Text)
    log_start_offset: Mapped[int | None] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(
        String(32), default=SessionSource.LOG.value, nullable=False
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    stop_reason: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = (
        Index("ix_game_session_profile_started", "profile_id", "started_at"),
        Index("ix_game_session_active", "profile_id", "ended_at"),
        Index("ix_game_session_deleted", "profile_id", "deleted_at"),
    )


class GameEvent(Base):
    __tablename__ = "game_event"

    id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("evt"))
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_session.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    event_time: Mapped[datetime] = mapped_column(nullable=False)
    video_time_ms: Mapped[int | None] = mapped_column(Integer)
    recording_time_ms: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), default="POWER_LOG", nullable=False)
    evidence_level: Mapped[str] = mapped_column(String(16), default="DIRECT", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(16), default="VERIFIED", nullable=False
    )
    raw_reference: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    parser_version: Mapped[str] = mapped_column(String(24), nullable=False)
    raw_line: Mapped[str | None] = mapped_column(Text)
    source_line_no: Mapped[int | None] = mapped_column(Integer)
    is_key: Mapped[bool] = mapped_column(default=False, nullable=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(64))
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("analysis_run.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utcnow)

    __table_args__ = (
        Index("ix_game_event_session_time", "session_id", "event_time"),
        Index("ix_game_event_type", "event_type"),
        Index("ix_game_event_session_dedupe", "session_id", "dedupe_key", unique=True),
    )


class Recording(Base, TimestampMixin):
    __tablename__ = "recording"

    id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("rec"))
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_session.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    source_path: Mapped[str | None] = mapped_column(Text)
    output_path: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    codec: Mapped[str | None] = mapped_column(String(64))
    resolution: Mapped[str | None] = mapped_column(String(32))
    fps: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(
        String(32), default=RecordingStatus.STARTING.value, nullable=False
    )
    checksum: Mapped[str | None] = mapped_column(String(128))
    source: Mapped[str] = mapped_column(
        String(16), default=RecordingSource.OBS.value, nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column()
    ended_at: Mapped[datetime | None] = mapped_column()
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_recording_profile_created", "profile_id", "created_at"),)


class LogSourceState(Base):
    __tablename__ = "log_source_state"

    id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("log"))
    path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    profile_id: Mapped[str | None] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE")
    )
    offset_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    file_identity: Mapped[str | None] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(nullable=False)
