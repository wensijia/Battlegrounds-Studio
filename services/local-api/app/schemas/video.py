from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.enums import RenderOrientation, VideoTaskType
from app.video.style import FULL_REPLAY_TEMPLATE_ID, ReplayTemplate, TimeSpliceSelection


class VideoTaskCreate(BaseModel):
    session_id: str
    task_type: VideoTaskType
    orientation: RenderOrientation = RenderOrientation.LANDSCAPE
    template_id: str = FULL_REPLAY_TEMPLATE_ID
    highlight_id: str | None = None
    bgm_paths: list[str] = Field(default_factory=list, max_length=2)
    force: bool = False
    time_splice: TimeSpliceSelection | None = None


class VideoTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_id: str
    session_id: str
    task_type: str
    status: str
    progress: float
    progress_message: str | None = None
    retry_count: int
    orientation: str
    template_id: str
    template_version: str
    highlight_id: str | None = None
    timeline_json: dict[str, Any] = Field(default_factory=dict)
    params_json: dict[str, Any] = Field(default_factory=dict)
    output_path: str | None = None
    cancel_requested: bool = False
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class VideoAssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_id: str
    session_id: str | None = None
    video_task_id: str | None = None
    video_type: str
    file_path: str
    duration_ms: int | None = None
    resolution: str | None = None
    file_size: int | None = None
    title: str | None = None
    description: str | None = None
    tags_json: list[str] = Field(default_factory=list)
    orientation: str = "LANDSCAPE"
    template_id: str | None = None
    cover_path: str | None = None
    review_status: str
    quality_status: str | None = None
    quality_report_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _file_exists(self) -> VideoAssetOut:
        self.file_exists = bool(self.file_path) and Path(self.file_path).is_file()
        self.cover_exists = bool(self.cover_path) and Path(str(self.cover_path)).is_file()
        return self

    file_exists: bool = True
    cover_exists: bool = False


class VideoTaskList(BaseModel):
    items: list[VideoTaskOut]
    total: int


class VideoTemplateSummary(BaseModel):
    id: str
    name: str
    version: str
    description: str = ""
    opening_ms: int = 0
    interaction_ms: int = 0
    outro_ms: int = 0
    target_lufs: float = -14.0
    true_peak_db: float = -1.0
    fps: int = 30
    encoder: str = "auto"
    builtin: bool = False
    is_override: bool = False
    speed_enabled: bool = False
    speed_uniform_enabled: bool = False
    speed_uniform_speed: float = 2.0
    speed_strategy: str = "CONTENT_FIRST"
    target_duration_ms: int | None = None
    time_splice_enabled: bool = False
    time_splice_max_segments: int = 8
    time_splice_default_gap_mode: str = "FAST_FORWARD"
    time_splice_default_gap_speed: float = 2.0


class VideoTemplateDetail(BaseModel):
    template: ReplayTemplate
    is_override: bool = False


class VideoTemplateDeleteResult(BaseModel):
    message: str
    reverted_to_builtin: bool


class VideoAssetDeleteResult(BaseModel):
    message: str
    files_deleted: int = 0
    file_errors: list[str] = Field(default_factory=list)


class PlaybackSegmentEdit(BaseModel):
    source_start_ms: int = Field(ge=0)
    source_end_ms: int = Field(ge=0)
    speed: float = Field(gt=0.0, le=8.0)
    locked: bool = False


class PlaybackPlanGenerate(BaseModel):
    template_id: str = FULL_REPLAY_TEMPLATE_ID


class PlaybackPlanSave(BaseModel):
    template_id: str = FULL_REPLAY_TEMPLATE_ID
    segments: list[PlaybackSegmentEdit]


class PlaybackPlanOut(BaseModel):
    version: str
    session_id: str
    template_id: str
    template_version: str
    strategy: str
    target_duration_ms: int | None = None
    source_duration_ms: int
    lead_in_ms: int = 0
    tail_ms: int = 0
    body_output_ms: int = 0
    output_duration_ms: int = 0
    reachable: bool = True
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    segments: list[dict[str, Any]] = Field(default_factory=list)
    generated_at: datetime
    stale: bool = False
