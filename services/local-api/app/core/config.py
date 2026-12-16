from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _repo_root() -> Path:
    """Resolve the repository root from this file (app/core/config.py)."""
    return Path(__file__).resolve().parents[4]


def _default_data_root() -> Path:
    override = os.environ.get("BGS_DATA_ROOT")
    if override:
        return Path(override)
    env = os.environ.get("BGS_ENV", "dev")
    if env in {"dev", "test"}:
        return _repo_root() / "data"
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / "BattlegroundsStudio"


class ObsSettings(BaseModel):
    """OBS connection settings (non-secret values only)."""

    mode: Literal["auto", "real", "mock"] = "auto"
    host: str = "127.0.0.1"
    port: int = 4455
    password_secret: str = "obs.websocket_password"
    scene_name: str | None = None
    connect_timeout_seconds: float = 3.0
    request_timeout_seconds: float = 8.0
    stop_timeout_seconds: float = 20.0
    # StopRecord can resolve before OBS has finished muxing a large file.
    finalize_timeout_seconds: float = 60.0
    # StartRecord is retried on a fresh connection when OBS rejects it.
    start_attempts: int = 3
    start_retry_seconds: float = 2.0

    @property
    def uri(self) -> str:
        return f"ws://{self.host}:{self.port}"


class AgentSettings(BaseModel):
    """Capture agent behaviour."""

    enabled: bool = True
    device_name: str = "local-device"
    process_names: list[str] = Field(
        default_factory=lambda: ["Hearthstone.exe", "Hearthstone"]
    )
    poll_interval_seconds: float = 2.0
    log_poll_interval_seconds: float = 0.5
    log_dir: str | None = None
    log_file_name: str = "Power.log"
    catchup_max_bytes: int = 8 * 1024 * 1024
    keep_raw_lines: bool = True
    # Create a low-confidence session from process lifecycle when logs are absent.
    process_fallback_enabled: bool = True
    fallback_start_seconds: float = 20.0


class Settings(BaseSettings):
    """Application settings, environment prefix ``BGS_`` (nested with ``__``)."""

    model_config = SettingsConfigDict(
        env_prefix="BGS_",
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Battlegrounds Studio"
    version: str = "0.20.0"
    env: Literal["dev", "test", "prod"] = "dev"
    host: str = "127.0.0.1"
    port: int = 8787
    data_root: Path = Field(default_factory=_default_data_root)
    database_url: str | None = None
    log_level: str = "INFO"
    log_json: bool = False
    auto_migrate: bool = True
    serve_frontend: bool = True
    analysis_auto_first_place: bool = True
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:1420",
            "http://localhost:1420",
            "tauri://localhost",
            "http://tauri.localhost",
        ]
    )
    obs: ObsSettings = Field(default_factory=ObsSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)

    @field_validator("data_root", mode="after")
    @classmethod
    def _resolve_data_root(cls, value: Path) -> Path:
        return Path(value).expanduser().resolve()

    def model_post_init(self, __context: object) -> None:
        if not self.database_url:
            db_path = self.data_root / "battlegrounds.db"
            self.database_url = f"sqlite:///{db_path.as_posix()}"

    # ------------------------------------------------------------------ paths
    @property
    def logs_dir(self) -> Path:
        return self.data_root / "logs"

    @property
    def recordings_dir(self) -> Path:
        return self.data_root / "recordings"

    @property
    def videos_dir(self) -> Path:
        return self.data_root / "videos"

    @property
    def covers_dir(self) -> Path:
        return self.data_root / "covers"

    @property
    def thumbnails_dir(self) -> Path:
        return self.data_root / "thumbnails"

    @property
    def profiles_dir(self) -> Path:
        return self.data_root / "profiles"

    @property
    def backups_dir(self) -> Path:
        return self.data_root / "backups"

    @property
    def secrets_dir(self) -> Path:
        return self.data_root / "secrets"

    @property
    def run_dir(self) -> Path:
        return self.data_root / "run"

    @property
    def frontend_dist(self) -> Path:
        return _repo_root() / "apps" / "desktop" / "dist"
