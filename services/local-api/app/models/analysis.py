from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import AnalysisStatus
from app.models.base import Base, TimestampMixin, new_id


class AnalysisRun(Base, TimestampMixin):
    """A persistent, retry-safe execution of the match analysis pipeline."""

    __tablename__ = "analysis_run"

    id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("run"))
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_session.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=AnalysisStatus.PENDING.value, nullable=False
    )
    trigger_kind: Mapped[str] = mapped_column(String(32), default="MANUAL", nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column()
    completed_at: Mapped[datetime | None] = mapped_column()
    stats_json: Mapped[dict[str, Any] | None] = mapped_column()
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_analysis_run_session_created", "session_id", "created_at"),
        Index("ix_analysis_run_status", "status"),
    )
