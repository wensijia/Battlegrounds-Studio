from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id


class UserProfile(Base, TimestampMixin):
    __tablename__ = "user_profile"

    id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("prof")
    )
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    avatar_path: Mapped[str | None] = mapped_column(String(1024))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = (Index("ix_user_profile_deleted_active", "deleted_at", "is_active"),)


class Device(Base, TimestampMixin):
    __tablename__ = "device"

    id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("dev"))
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("user_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_name: Mapped[str] = mapped_column(String(120), nullable=False, default="local-device")
    hostname: Mapped[str | None] = mapped_column(String(255))
    agent_version: Mapped[str | None] = mapped_column(String(32))
    last_seen_at: Mapped[datetime | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(32), default="UNKNOWN", nullable=False)
