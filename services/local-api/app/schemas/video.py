from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.enums import RenderOrientation, VideoTaskType


class VideoTaskCreate(BaseModel):
    session_id: str
    task_type: VideoTaskType
    orientation: RenderOrientation = RenderOrientation.LANDSCAPE
    highlight_id: str | None = None
    force: bool = False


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
