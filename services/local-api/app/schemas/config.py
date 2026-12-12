from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings


class RuntimeConfig(BaseModel):
    """User-editable configuration. Every key is persisted in ``system_config``."""

    capture_auto_record: bool = True
    capture_fallback_record: bool = True
    capture_fallback_seconds: float = Field(default=20.0, ge=0.0, le=600.0)
    capture_poll_seconds: float = Field(default=2.0, ge=0.5, le=60.0)
    capture_post_game_max_wait_seconds: float = Field(default=60.0, ge=10.0, le=180.0)
    capture_log_dir: str | None = None
    privacy_keep_raw_lines: bool = False
    ui_theme: str = Field(default="dark", pattern="^(dark|light|system)$")

    @field_validator("capture_log_dir")
    @classmethod
    def normalize_log_dir(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ConfigOut(BaseModel):
    values: RuntimeConfig
    defaults: RuntimeConfig
    editable: bool = True
    environment: str
    data_root: str
    obs_mode: str
    agent_enabled: bool


class ConfigUpdate(BaseModel):
    capture_auto_record: bool | None = None
    capture_fallback_record: bool | None = None
    capture_fallback_seconds: float | None = Field(default=None, ge=0.0, le=600.0)
    capture_poll_seconds: float | None = Field(default=None, ge=0.5, le=60.0)
    capture_post_game_max_wait_seconds: float | None = Field(default=None, ge=10.0, le=180.0)
    capture_log_dir: str | None = None
    privacy_keep_raw_lines: bool | None = None
    ui_theme: str | None = Field(default=None, pattern="^(dark|light|system)$")

    def patch(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True, exclude_none=False)


class DirectoriesOut(BaseModel):
    data_root: str
    directories: list[dict[str, Any]]


def runtime_config_from_settings(settings: Settings) -> RuntimeConfig:
    """Environment defaults used when no persisted value exists."""
    return RuntimeConfig(
        capture_poll_seconds=settings.agent.poll_interval_seconds,
        capture_fallback_seconds=settings.agent.fallback_start_seconds,
        capture_log_dir=str(settings.agent.log_dir) if settings.agent.log_dir else None,
        privacy_keep_raw_lines=settings.agent.keep_raw_lines,
        capture_fallback_record=settings.agent.process_fallback_enabled,
    )
