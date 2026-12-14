from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import ReviewStatus, TaskStatus
from app.models.base import Base, TimestampMixin, new_id


class Highlight(Base, TimestampMixin):
    __tablename__ = "highlight"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("hl")
    )
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_session.id", ondelete="CASCADE"), nullable=False
    )
    profile_id: Mapped[str | None] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE")
    )
    start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    category: Mapped[str | None] = mapped_column(String(48))
    highlight_type: Mapped[str | None] = mapped_column(String(48))
    title: Mapped[str | None] = mapped_column(String(200))
    explanation: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="PROPOSED", nullable=False)
    event_ids_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    selected: Mapped[bool] = mapped_column(default=True, nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column()
    metadata_json: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)

    __table_args__ = (
        Index("ix_highlight_session_score", "session_id", "score"),
        Index("ix_highlight_profile_session", "profile_id", "session_id"),
    )


class VideoTask(Base, TimestampMixin):
    __tablename__ = "video_task"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("vtask")
    )
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_session.id", ondelete="CASCADE"), nullable=False
    )
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=TaskStatus.QUEUED.value, nullable=False
    )
    progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    progress_message: Mapped[str | None] = mapped_column(String(200))
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    orientation: Mapped[str] = mapped_column(String(16), default="LANDSCAPE", nullable=False)
    template_id: Mapped[str] = mapped_column(
        String(64), default="battlegrounds_full_replay", nullable=False
    )
    template_version: Mapped[str] = mapped_column(
        String(24), default="phase4-v1", nullable=False
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(160), unique=True)
    highlight_id: Mapped[str | None] = mapped_column(
        ForeignKey("highlight.id", ondelete="SET NULL")
    )
    timeline_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output_path: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(default=False, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column()
    completed_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = (
        Index("ix_video_task_status_created", "status", "created_at"),
        Index("ix_video_task_session_type", "session_id", "task_type", "orientation"),
    )


class VideoAsset(Base, TimestampMixin):
    __tablename__ = "video_asset"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("vid")
    )
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str | None] = mapped_column(
        ForeignKey("game_session.id", ondelete="SET NULL")
    )
    video_task_id: Mapped[str | None] = mapped_column(
        ForeignKey("video_task.id", ondelete="SET NULL")
    )
    video_type: Mapped[str] = mapped_column(String(32), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    resolution: Mapped[str | None] = mapped_column(String(32))
    file_size: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    orientation: Mapped[str] = mapped_column(String(16), default="LANDSCAPE", nullable=False)
    template_id: Mapped[str | None] = mapped_column(String(64))
    quality_report_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    cover_path: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(
        String(32), default=ReviewStatus.DRAFT.value, nullable=False
    )
    quality_status: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (Index("ix_video_asset_review_status", "review_status"),)


class VideoTemplate(Base, TimestampMixin):
    """Per-profile override of an externalised render template."""

    __tablename__ = "video_template"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("vtpl")
    )
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "profile_id", "template_id", name="uq_video_template_profile_template"
        ),
    )


class VideoPlaybackPlan(Base, TimestampMixin):
    """Saved speed-ramp plan for one session and template."""

    __tablename__ = "video_playback_plan"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("vplan")
    )
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_session.id", ondelete="CASCADE"), nullable=False
    )
    template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    template_version: Mapped[str] = mapped_column(String(32), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(32), nullable=False)
    strategy: Mapped[str] = mapped_column(String(32), nullable=False)
    target_duration_ms: Mapped[int | None] = mapped_column(Integer)
    source_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    output_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    reachable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    segments_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    warnings_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = (
        UniqueConstraint(
            "session_id", "template_id", name="uq_video_playback_plan_session_template"
        ),
        Index("ix_video_playback_plan_profile_session", "profile_id", "session_id"),
    )


class ReviewRecord(Base):
    __tablename__ = "review_record"

    id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("rev"))
    video_asset_id: Mapped[str] = mapped_column(
        ForeignKey("video_asset.id", ondelete="CASCADE"), nullable=False
    )
    reviewer: Mapped[str] = mapped_column(String(80), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    before_json: Mapped[dict[str, Any] | None] = mapped_column()
    after_json: Mapped[dict[str, Any] | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(nullable=False)

    __table_args__ = (Index("ix_review_record_video", "video_asset_id", "created_at"),)
