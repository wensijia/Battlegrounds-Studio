from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ObsStatusOut(BaseModel):
    mode: str
    configured: bool
    connected: bool
    recording: bool
    server_version: str | None = None
    last_error: str | None = None
    mock: bool = False


class LogSourceOut(BaseModel):
    path: str | None = None
    exists: bool = False
    offset_bytes: int = 0
    file_size: int = 0
    last_line_at: datetime | None = None
    status: str = "UNKNOWN"
    detail: str | None = None


class ToolingOut(BaseModel):
    """Resolved external binaries required for recording and rendering."""

    ffmpeg: str | None = None
    ffprobe: str | None = None
    missing: list[str] = Field(default_factory=list)


class AgentStatusOut(BaseModel):
    running: bool
    enabled: bool
    state: str
    game_process_detected: bool
    game_process_names: list[str] = Field(default_factory=list)
    active_profile_id: str | None = None
    active_session_id: str | None = None
    obs: ObsStatusOut
    log_source: LogSourceOut
    tools: ToolingOut = Field(default_factory=ToolingOut)
    last_error: str | None = None
    started_at: datetime | None = None
    updated_at: datetime | None = None


class LogDirCandidate(BaseModel):
    path: str
    exists: bool
    writable: bool
    source: str
    confidence: float
    has_power_log: bool = False


class LogDirDiscoveryOut(BaseModel):
    candidates: list[LogDirCandidate]
    selected: str | None
    manual_override: str | None


class LogDirValidateRequest(BaseModel):
    path: str


class LogDirValidationOut(BaseModel):
    path: str
    exists: bool
    has_power_log: bool
    message: str


class ObsTestOut(BaseModel):
    connected: bool
    server_version: str | None = None
    error: str | None = None
    mode: str


class ObsPasswordUpdate(BaseModel):
    password: str = Field(default="", max_length=512)


class ObsPasswordResult(BaseModel):
    stored: bool
    secret_name: str


class AgentCommandResult(BaseModel):
    accepted: bool
    message: str
