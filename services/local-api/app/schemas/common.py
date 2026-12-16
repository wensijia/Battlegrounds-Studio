from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MessageResponse(BaseModel):
    message: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
    request_id: str | None = None


class DiskUsage(BaseModel):
    total_bytes: int
    used_bytes: int
    free_bytes: int
    percent_used: float


class DirectoryInfo(BaseModel):
    key: str
    label: str
    path: str
    exists: bool
    writable: bool
    file_count: int = 0
    size_bytes: int = 0


class HealthResponse(BaseModel):
    status: str
    version: str
    time: datetime
    database: str
    data_root: str
    agent_running: bool
    obs_mode: str


class ApiInfo(BaseModel):
    name: str = "Battlegrounds Studio Local API"
    version: str
    api_version: str = "v1"
    docs_url: str = "/docs"


class Paginated(BaseModel):
    total: int
    limit: int
    offset: int


class SessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_id: str
    game_mode: str
    started_at: datetime
    ended_at: datetime | None = None
    result_rank: int | None = None
    hero_id: str | None = None
    hero_name: str | None = None
    recording_status: str
    analysis_status: str
    source: str
    confidence: float
    stop_reason: str | None = None
    error_message: str | None = None


class RecordingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    profile_id: str
    source_path: str | None = None
    output_path: str | None = None
    duration_ms: int | None = None
    file_size: int | None = None
    codec: str | None = None
    resolution: str | None = None
    fps: float | None = None
    status: str
    source: str
    started_at: datetime | None = None
    ended_at: datetime | None = None
    error_message: str | None = None
    file_exists: bool = True

    @model_validator(mode="after")
    def _check_file(self) -> RecordingOut:
        target = self.output_path or self.source_path
        self.file_exists = bool(target and Path(target).is_file())
        return self


class DeleteSessionResult(BaseModel):
    message: str
    files_deleted: int = 0
    file_errors: list[str] = Field(default_factory=list)


class BatchDeleteSessionsRequest(BaseModel):
    session_ids: list[str] = Field(min_length=1, max_length=200)
    delete_files: bool = False

    @field_validator("session_ids")
    @classmethod
    def _normalize_session_ids(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in value:
            session_id = raw.strip()
            if not session_id:
                raise ValueError("session_ids must not contain empty values")
            if session_id not in seen:
                seen.add(session_id)
                normalized.append(session_id)
        return normalized


class BatchDeleteSessionsResult(BaseModel):
    message: str
    requested: int
    deleted: int
    deleted_ids: list[str]
    missing_ids: list[str]
    files_deleted: int = 0
    file_errors: list[str] = Field(default_factory=list)


class SessionDetail(SessionSummary):
    recording: RecordingOut | None = None
    event_counts: dict[str, int] = Field(default_factory=dict)
    highlights: int = 0


class GameEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    event_type: str
    event_time: datetime
    video_time_ms: int | None = None
    source: str
    evidence_level: str = "DIRECT"
    verification_status: str = "VERIFIED"
    raw_reference: str | None = None
    source_line_no: int | None = None
    confidence: float
    payload: dict[str, Any] = Field(default_factory=dict, validation_alias="payload_json")
    parser_version: str
    created_at: datetime
