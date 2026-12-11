from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.domain.enums import RenderOrientation, VideoTaskType

TIMELINE_VERSION = "1.0"
TEMPLATE_VERSION = "phase4-v1"

ORIENTATION_SIZE: dict[RenderOrientation, tuple[int, int]] = {
    RenderOrientation.LANDSCAPE: (1920, 1080),
    RenderOrientation.PORTRAIT: (1080, 1920),
}


class SourceSpec(BaseModel):
    path: str
    duration_ms: int = Field(ge=1)
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    fps: float = Field(default=60.0, gt=0)
    has_audio: bool = False
    codec: str | None = None


class ClipSpec(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    label: str | None = None

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


class SubtitleCue(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=240)
    style: Literal["Event", "Title"] = "Event"

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


class TimelineDocument(BaseModel):
    version: str = TIMELINE_VERSION
    template_version: str = TEMPLATE_VERSION
    session_id: str
    profile_id: str
    template: VideoTaskType
    orientation: RenderOrientation
    width: int = Field(ge=320)
    height: int = Field(ge=320)
    fps: int = Field(default=60, ge=24, le=120)
    source: SourceSpec
    clips: list[ClipSpec] = Field(min_length=1)
    subtitles: list[SubtitleCue] = Field(default_factory=list)
    title: str = Field(default="Battlegrounds", max_length=120)
    subtitle: str = Field(default="", max_length=200)
    created_at: datetime

    @model_validator(mode="after")
    def _validate(self) -> TimelineDocument:
        expected = ORIENTATION_SIZE[self.orientation]
        if (self.width, self.height) != expected:
            raise ValueError(
                f"{self.orientation} requires {expected[0]}x{expected[1]}"
            )
        for clip in self.clips:
            if clip.end_ms <= clip.start_ms:
                raise ValueError("clip end must be after start")
            if clip.end_ms > self.source.duration_ms + 2000:
                raise ValueError("clip exceeds source duration")
        for cue in self.subtitles:
            if cue.end_ms <= cue.start_ms:
                raise ValueError("subtitle end must be after start")
        return self

    def total_duration_ms(self) -> int:
        return sum(clip.duration_ms for clip in self.clips)

    def to_payload(self) -> dict[str, object]:
        return self.model_dump(mode="json")


def build_source_spec(path: Path, metadata: dict[str, Any]) -> SourceSpec:
    return SourceSpec(
        path=str(path),
        duration_ms=int(metadata.get("duration_ms") or 1),
        width=int(metadata.get("width") or 1920),
        height=int(metadata.get("height") or 1080),
        fps=float(metadata.get("fps") or 60.0),
        has_audio=bool(metadata.get("has_audio")),
        codec=str(metadata["codec"]) if metadata.get("codec") else None,
    )
