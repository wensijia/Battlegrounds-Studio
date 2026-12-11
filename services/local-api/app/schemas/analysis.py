from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TimelineEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    session_id: str
    event_type: str
    event_time: datetime
    recording_time_ms: int | None = None
    video_time_ms: int | None = None
    source: str
    evidence_level: str = "DIRECT"
    verification_status: str = "VERIFIED"
    raw_reference: str | None = None
    source_line_no: int | None = None
    confidence: float
    payload: dict[str, Any] = Field(default_factory=dict, validation_alias="payload_json")
    parser_version: str
    is_key: bool = False
    raw_line: str | None = None
    created_at: datetime


class HighlightOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    session_id: str
    start_ms: int
    end_ms: int
    score: float
    category: str | None = None
    highlight_type: str | None = None
    title: str | None = None
    reason: str | None = None
    status: str
    event_ids: list[str] = Field(default_factory=list, validation_alias="event_ids_json")
    confidence: float
    selected: bool
    edited_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict, validation_alias="metadata_json")
    duration_ms: int = 0

    @model_validator(mode="after")
    def _set_duration(self) -> HighlightOut:
        self.duration_ms = max(0, self.end_ms - self.start_ms)
        return self


class AnalysisRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_id: str
    session_id: str
    status: str
    trigger_kind: str
    parser_version: str
    retry_count: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    stats: dict[str, Any] | None = Field(default=None, validation_alias="stats_json")
    error_code: str | None = None
    error_message: str | None = None


class AnalysisOut(BaseModel):
    session_id: str
    analysis_status: str
    highlight_score: float
    summary: dict[str, Any]
    run: AnalysisRunOut | None = None
    highlights: list[HighlightOut] = Field(default_factory=list)


class AnalysisRequest(BaseModel):
    force: bool = False


class HighlightUpdate(BaseModel):
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    status: str | None = None


class ScoringRulesOut(BaseModel):
    weights: dict[str, float]
    options: dict[str, float]
