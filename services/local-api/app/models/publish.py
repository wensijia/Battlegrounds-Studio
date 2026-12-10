from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import PublishStatus
from app.models.base import Base, TimestampMixin, new_id


class PublishAccount(Base, TimestampMixin):
    __tablename__ = "publish_account"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("acct")
    )
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    account_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Reference into the OS secret store; never the credential itself.
    credential_ref: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(32), default="UNKNOWN", nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)

    __table_args__ = (Index("ix_publish_account_profile", "profile_id", "platform"),)


class PublishTask(Base, TimestampMixin):
    __tablename__ = "publish_task"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("pub")
    )
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False
    )
    video_asset_id: Mapped[str] = mapped_column(
        ForeignKey("video_asset.id", ondelete="CASCADE"), nullable=False
    )
    publish_account_id: Mapped[str] = mapped_column(
        ForeignKey("publish_account.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=PublishStatus.DRAFT_READY.value, nullable=False
    )
    remote_id: Mapped[str | None] = mapped_column(String(128))
    remote_url: Mapped[str | None] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column()
    published_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = (Index("ix_publish_task_status_created", "status", "created_at"),)
