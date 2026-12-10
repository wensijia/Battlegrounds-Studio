from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id


class SystemConfig(Base, TimestampMixin):
    """Key/value configuration. Secrets must never be stored in ``value_json``."""

    __tablename__ = "system_config"

    id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("cfg"))
    scope: Mapped[str] = mapped_column(String(48), default="global", nullable=False)
    config_key: Mapped[str] = mapped_column(String(120), nullable=False)
    value_json: Mapped[Any] = mapped_column(JSON, nullable=True)
    encrypted_value: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (UniqueConstraint("scope", "config_key", name="uq_system_config_scope_key"),)
