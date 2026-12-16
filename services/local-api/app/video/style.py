"""Declarative style specification for the full-replay video template.

Every visual and audio parameter lives in JSON under ``services/local-api/
templates``. Nothing in this module hard-codes a duration, colour or layout;
FFmpeg commands are derived from the validated model instead.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

FULL_REPLAY_TEMPLATE_ID = "battlegrounds_full_replay"
LEGACY_FULL_TEMPLATE_ID = "phase4-v1"

_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_ID = re.compile(r"^[a-z0-9_]{1,64}$")
_TRACK_ID = re.compile(r"^[a-z0-9_]{1,32}$")

TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates"


def validate_color(value: str) -> str:
    if not _HEX_COLOR.match(value):
        raise ValueError(f"colour must look like #RRGGBB or #AARRGGBB, got {value!r}")
    return value.upper()


class TextStyle(BaseModel):
    font: str = Field(default="Microsoft YaHei", max_length=120)
    size: int = Field(default=64, ge=8, le=320)
    color: str = "#FFFFFF"
    bold: bool = False
    outline: int = Field(default=0, ge=0, le=40)
    outline_color: str = "#FF1A1020"
    shadow: int = Field(default=0, ge=0, le=40)
    shadow_color: str = "#99000000"
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    line_spacing: int = Field(default=12, ge=-100, le=400)
    letter_spacing: int = Field(default=0, ge=-50, le=200)
    align: Literal["left", "center", "right"] = "center"

    @field_validator("color", "outline_color", "shadow_color")
    @classmethod
    def _color(cls, value: str) -> str:
        return validate_color(value)


class TextLine(TextStyle):
    text: str = Field(min_length=1, max_length=160)


class OpeningSpec(BaseModel):
    enabled: bool = True
    duration_ms: int = Field(default=4500, ge=1000, le=15000)
    background: Literal["game_frame", "color"] = "game_frame"
    background_frame_ms: int = Field(default=0, ge=0)
    background_color: str = "#0B0D11"
    dim: float = Field(default=0.42, ge=0.0, le=0.95)
    blur: float = Field(default=0.0, ge=0.0, le=40.0)
    block_offset_y: int = Field(default=0, ge=-900, le=900)
    fade_in_ms: int = Field(default=500, ge=0, le=5000)
    fade_out_ms: int = Field(default=400, ge=0, le=5000)
    brand_image: str | None = None
    brand_position: Literal["top-left", "top-right", "bottom-left", "bottom-right"] = (
        "bottom-right"
    )
    brand_width: int = Field(default=168, ge=32, le=720)
    brand_opacity: float = Field(default=0.9, ge=0.0, le=1.0)
    lines: list[TextLine] = Field(min_length=1, max_length=6)

    @field_validator("background_color")
    @classmethod
    def _color(cls, value: str) -> str:
        return validate_color(value)

    @model_validator(mode="after")
    def _fades_fit(self) -> OpeningSpec:
        if self.fade_in_ms + self.fade_out_ms >= self.duration_ms:
            raise ValueError("opening fades must be shorter than the segment")
        return self


class BodySpec(BaseModel):
    scale_mode: Literal["fit"] = "fit"
    background_color: str = "#000000"
    preserve_game_ui: bool = True
    allow_picture_in_picture: bool = False
    color_grade: bool = False

    @field_validator("background_color")
    @classmethod
    def _color(cls, value: str) -> str:
        return validate_color(value)


class HudFields(BaseModel):
    nickname: bool = True
    date: bool = True
    match_no: bool = True
    brand: bool = True


class HudSpec(BaseModel):
    enabled: bool = True
    opacity: float = Field(default=0.5, ge=0.0, le=1.0)
    position: Literal["top-left", "top-right", "bottom-left", "bottom-right"] = "top-right"
    margin_px: int = Field(default=48, ge=0, le=400)
    font: str = Field(default="Microsoft YaHei", max_length=120)
    size: int = Field(default=26, ge=10, le=80)
    color: str = "#F4F4F4"
    outline: int = Field(default=0, ge=0, le=12)
    fields: HudFields = Field(default_factory=HudFields)

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        return validate_color(value)


class InteractionSpec(BaseModel):
    enabled: bool = True
    duration_ms: int = Field(default=1500, ge=300, le=8000)
    background: Literal["last_frame", "color"] = "last_frame"
    background_color: str = "#0B0D11"
    dim: float = Field(default=0.5, ge=0.0, le=0.95)
    blur: float = Field(default=0.0, ge=0.0, le=40.0)
    block_offset_y: int = Field(default=0, ge=-900, le=900)
    fade_in_ms: int = Field(default=260, ge=0, le=3000)
    fade_out_ms: int = Field(default=220, ge=0, le=3000)
    lines: list[TextLine] = Field(min_length=1, max_length=4)

    @field_validator("background_color")
    @classmethod
    def _color(cls, value: str) -> str:
        return validate_color(value)

    @model_validator(mode="after")
    def _fades_fit(self) -> InteractionSpec:
        if self.fade_in_ms + self.fade_out_ms >= self.duration_ms:
            raise ValueError("interaction fades must be shorter than the segment")
        return self


class OutroSpec(BaseModel):
    enabled: bool = True
    mode: Literal["none", "generated", "image", "video"] = "generated"
    asset_path: str | None = None
    duration_ms: int = Field(default=5500, ge=500, le=60000)
    fade_out_ms: int = Field(default=900, ge=0, le=10000)
    hard_cut: bool = True
    dim: float = Field(default=0.0, ge=0.0, le=0.95)
    lines: list[TextLine] = Field(default_factory=list, max_length=4)

    @property
    def active(self) -> bool:
        return self.enabled and self.mode != "none"

    @model_validator(mode="after")
    def _asset_required(self) -> OutroSpec:
        if self.active and self.mode in {"image", "video"} and not self.asset_path:
            raise ValueError(f"outro mode {self.mode} requires asset_path")
        return self


class CoverSpec(BaseModel):
    """Cover image settings; disabled covers are not rendered for the task."""

    enabled: bool = True
    title_override: str = Field(default="", max_length=160)
    subtitle_override: str = Field(default="", max_length=240)
    show_brand: bool = True
    brand_badge: str = Field(default="B", min_length=1, max_length=2)
    brand_text: str = Field(default="BATTLEGROUNDS STUDIO", max_length=80)
    show_hero: bool = True
    show_rank: bool = True
    show_duration: bool = True
    show_date: bool = True
    show_evidence: bool = True
    evidence_text: str = Field(default="由 Power.log 与本地录像生成 · 事件证据分级", max_length=160)
    background_top: str = "#0C0E12"
    background_bottom: str = "#261F16"
    accent_color: str = "#F0B44A"
    title_color: str = "#FFFFFF"
    text_color: str = "#D6D0C4"
    footer_color: str = "#949088"

    @field_validator(
        "background_top",
        "background_bottom",
        "accent_color",
        "title_color",
        "text_color",
        "footer_color",
    )
    @classmethod
    def _color(cls, value: str) -> str:
        return validate_color(value)


class DuckingSpec(BaseModel):
    enabled: bool = True
    threshold: float = Field(default=0.05, gt=0.0, le=1.0)
    ratio: float = Field(default=6.0, ge=1.0, le=20.0)
    attack_ms: int = Field(default=200, ge=0, le=2000)
    release_ms: int = Field(default=600, ge=0, le=5000)


class AudioTrackSpec(BaseModel):
    id: str
    kind: Literal["source", "bgm", "voice"]
    enabled: bool = True
    path: str | None = None
    volume: float = Field(default=1.0, ge=0.0, le=2.0)
    start_ms: int = Field(default=0, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    fade_in_ms: int = Field(default=0, ge=0)
    fade_out_ms: int = Field(default=0, ge=0)
    loop: bool = False
    ducking: bool = False

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _TRACK_ID.match(value):
            raise ValueError("track id must be lowercase letters, digits or underscore")
        return value

    @model_validator(mode="after")
    def _consistent(self) -> AudioTrackSpec:
        if self.kind in {"bgm", "voice"} and self.enabled and not self.path:
            raise ValueError(f"enabled {self.kind} track {self.id} requires a path")
        if self.end_ms is not None and self.end_ms <= self.start_ms:
            raise ValueError(f"track {self.id} end must be after start")
        return self


class AudioMixSpec(BaseModel):
    target_lufs: float = Field(default=-14.0, ge=-40.0, le=-5.0)
    true_peak_db: float = Field(default=-1.0, ge=-9.0, le=0.0)
    lra: float = Field(default=11.0, ge=1.0, le=50.0)
    sample_rate: int = Field(default=48000, ge=32000, le=192000)
    channels: int = Field(default=2, ge=1, le=2)
    bitrate: str = Field(default="256k", pattern=r"^\d{2,3}k$")
    tracks: list[AudioTrackSpec] = Field(min_length=1)
    ducking: DuckingSpec = Field(default_factory=DuckingSpec)

    @model_validator(mode="after")
    def _tracks(self) -> AudioMixSpec:
        ids = [track.id for track in self.tracks]
        if len(ids) != len(set(ids)):
            raise ValueError("audio track ids must be unique")
        sources = [track for track in self.tracks if track.kind == "source"]
        if len(sources) > 1:
            raise ValueError("at most one source audio track is supported")
        if self.channels != 2:
            raise ValueError("currently only stereo mixing is supported")
        return self

    @property
    def source_track(self) -> AudioTrackSpec | None:
        return next((track for track in self.tracks if track.kind == "source"), None)


class OutputSpec(BaseModel):
    container: Literal["mp4"] = "mp4"
    video_codec: Literal["h264"] = "h264"
    encoder: Literal["auto", "h264_nvenc", "libx264"] = "auto"
    fallback_encoder: Literal["libx264"] = "libx264"
    width: int = Field(default=1920, ge=320, le=3840)
    height: int = Field(default=1080, ge=240, le=2160)
    fps: int = Field(default=30, ge=24, le=60)
    video_bitrate_mbps: float = Field(default=10.0, ge=1.0, le=50.0)
    max_bitrate_mbps: float = Field(default=12.0, ge=1.0, le=60.0)
    pixel_format: Literal["yuv420p", "yuv420p10le"] = "yuv420p"
    fade_to_black_ms: int = Field(default=1000, ge=0, le=10000)
    allow_upscale: bool = False

    @model_validator(mode="after")
    def _bitrate(self) -> OutputSpec:
        if self.max_bitrate_mbps < self.video_bitrate_mbps:
            raise ValueError("max bitrate must be greater than the target bitrate")
        if self.width % 2 or self.height % 2:
            raise ValueError("output dimensions must be even")
        return self


class SpeedProfileSpec(BaseModel):
    """Default playback speed per timeline segment type."""

    key_recruit: float = Field(default=1.0, ge=1.0, le=1.5)
    recruit: float = Field(default=2.0, ge=1.5, le=3.0)
    thinking: float = Field(default=3.0, ge=2.0, le=5.0)
    idle: float = Field(default=5.0, ge=3.0, le=8.0)
    combat: float = Field(default=1.0, ge=1.0, le=1.0)
    key_combat: float = Field(default=1.0, ge=1.0, le=1.0)
    final_combat: float = Field(default=1.0, ge=1.0, le=1.0)
    result: float = Field(default=1.0, ge=1.0, le=1.5)


class SpeedAudioSpec(BaseModel):
    """How the game track is attenuated on accelerated segments."""

    duck_from_speed: float = Field(default=3.0, ge=1.0, le=8.0)
    duck_db: float = Field(default=-6.0, ge=-24.0, le=0.0)
    mute_from_speed: float = Field(default=5.0, ge=1.0, le=8.0)

    def gain_for(self, speed: float) -> float:
        if speed >= self.mute_from_speed:
            return 0.0
        if speed >= self.duck_from_speed:
            return 10 ** (self.duck_db / 20)
        return 1.0


class SpeedUniformSpec(BaseModel):
    """Whole-body constant speed, mutually exclusive with segmented speed."""

    enabled: bool = False
    speed: float = Field(default=2.0, ge=1.0, le=8.0)


class SpeedSpec(BaseModel):
    """Declarative speed policy. Disabled by default for old templates."""

    enabled: bool = False
    uniform: SpeedUniformSpec = Field(default_factory=SpeedUniformSpec)
    strategy: Literal["CONTENT_FIRST", "TARGET_DURATION"] = "CONTENT_FIRST"
    target_duration_ms: int | None = Field(default=None, ge=0, le=4 * 60 * 60 * 1000)
    protect_key_events: bool = True
    protect_combats: bool = True
    context_before_ms: int = Field(default=3000, ge=0, le=30000)
    context_after_ms: int = Field(default=3000, ge=0, le=30000)
    thinking_after_ms: int = Field(default=12000, ge=1000, le=120000)
    idle_after_ms: int = Field(default=30000, ge=1000, le=600000)
    result_hold_ms: int = Field(default=8000, ge=1000, le=30000)
    max_speed: float = Field(default=8.0, ge=1.0, le=8.0)
    profiles: SpeedProfileSpec = Field(default_factory=SpeedProfileSpec)
    audio: SpeedAudioSpec = Field(default_factory=SpeedAudioSpec)

    @property
    def active(self) -> bool:
        return self.enabled or self.uniform.enabled

    @model_validator(mode="after")
    def _thresholds(self) -> SpeedSpec:
        if self.enabled and self.uniform.enabled:
            raise ValueError(
                "segmented speed and uniform speed are mutually exclusive"
            )
        if self.uniform.speed > self.max_speed:
            raise ValueError("uniform speed cannot exceed max_speed")
        if self.thinking_after_ms >= self.idle_after_ms:
            raise ValueError("thinking threshold must be shorter than idle threshold")
        if self.target_duration_ms == 0:
            self.target_duration_ms = None
        return self


class TimeSpliceSpec(BaseModel):
    """Template switch and defaults for hand-marked time-range splicing."""

    enabled: bool = False
    max_segments: int = Field(default=8, ge=1, le=16)
    default_gap_mode: Literal["FAST_FORWARD", "REMOVE"] = "FAST_FORWARD"
    default_gap_speed: float = Field(default=2.0, ge=1.1, le=8.0)


class TimeSpliceRange(BaseModel):
    """A source-video interval the user wants to keep at normal speed."""

    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> TimeSpliceRange:
        if self.end_ms <= self.start_ms:
            raise ValueError("time range end must be after start")
        return self


class TimeSpliceGap(BaseModel):
    """A render-time action for one unmarked gap between kept ranges."""

    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    mode: Literal["FAST_FORWARD", "REMOVE"]
    speed: float | None = Field(default=None, ge=1.1, le=8.0)

    @model_validator(mode="after")
    def _ordered(self) -> TimeSpliceGap:
        if self.end_ms <= self.start_ms:
            raise ValueError("gap end must be after start")
        return self


class TimeSpliceSelection(BaseModel):
    """Render-time ranges plus an optional action for every unmarked gap.

    ``gaps`` is the current request format and must describe every derived
    unmarked interval in source order. The top-level ``gap_mode`` / ``gap_speed``
    fields remain as a fallback for older requests and for gaps without an
    explicit speed.
    """

    ranges: list[TimeSpliceRange] = Field(min_length=1, max_length=16)
    gap_mode: Literal["FAST_FORWARD", "REMOVE"] | None = None
    gap_speed: float | None = Field(default=None, ge=1.1, le=8.0)
    gaps: list[TimeSpliceGap] | None = Field(default=None, max_length=17)


class ReplayTemplate(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=120)
    version: str = Field(default="1.0.0", max_length=32)
    description: str = Field(default="", max_length=400)
    orientation: Literal["LANDSCAPE"] = "LANDSCAPE"
    opening: OpeningSpec
    body: BodySpec = Field(default_factory=BodySpec)
    hud: HudSpec = Field(default_factory=HudSpec)
    interaction: InteractionSpec
    outro: OutroSpec
    cover: CoverSpec = Field(default_factory=CoverSpec)
    audio: AudioMixSpec
    output: OutputSpec = Field(default_factory=OutputSpec)
    speed: SpeedSpec = Field(default_factory=SpeedSpec)
    time_splice: TimeSpliceSpec = Field(default_factory=TimeSpliceSpec)

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _ID.match(value):
            raise ValueError("template id must be lowercase letters, digits or underscore")
        return value

    @model_validator(mode="after")
    def _mutually_exclusive_policies(self) -> ReplayTemplate:
        if self.time_splice.enabled and self.speed.active:
            raise ValueError("time-range splicing and speed policy are mutually exclusive")
        return self

    def summary(self) -> dict[str, object]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "opening_ms": self.opening.duration_ms if self.opening.enabled else 0,
            "interaction_ms": self.interaction.duration_ms if self.interaction.enabled else 0,
            "outro_ms": self.outro.duration_ms if self.outro.active else 0,
            "target_lufs": self.audio.target_lufs,
            "true_peak_db": self.audio.true_peak_db,
            "fps": self.output.fps,
            "encoder": self.output.encoder,
            "speed_enabled": self.speed.enabled,
            "speed_uniform_enabled": self.speed.uniform.enabled,
            "speed_uniform_speed": self.speed.uniform.speed,
            "speed_strategy": self.speed.strategy,
            "target_duration_ms": self.speed.target_duration_ms,
            "time_splice_enabled": self.time_splice.enabled,
            "time_splice_max_segments": self.time_splice.max_segments,
            "time_splice_default_gap_mode": self.time_splice.default_gap_mode,
            "time_splice_default_gap_speed": self.time_splice.default_gap_speed,
        }


def load_template_file(path: Path) -> ReplayTemplate:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"Cannot read template {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Template {path} is not valid JSON: {exc}") from exc
    return ReplayTemplate.model_validate(payload)


IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})
VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".mkv", ".webm", ".m4v"})
AUDIO_SUFFIXES = frozenset({".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"})


def resolve_media_path(raw: str, suffixes: frozenset[str]) -> Path:
    """Validate a user-supplied absolute media path (audio, image or video)."""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ValueError(f"media path must be absolute: {raw}")
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"media file does not exist: {raw}") from exc
    if not resolved.is_file():
        raise ValueError(f"media path is not a file: {raw}")
    if resolved.suffix.lower() not in suffixes:
        raise ValueError(
            f"unsupported media type {resolved.suffix!r}; expected one of "
            + ", ".join(sorted(suffixes))
        )
    return resolved


class TemplateRegistry:
    """Loads built-in templates from disk and validates them on access."""

    def __init__(self, directory: Path | None = None) -> None:
        self._directory = directory or TEMPLATE_DIR

    @property
    def directory(self) -> Path:
        return self._directory

    def _paths(self) -> list[Path]:
        if not self._directory.is_dir():
            return []
        return sorted(self._directory.glob("*.json"))

    def has(self, template_id: str) -> bool:
        return (self._directory / f"{template_id}.json").is_file()

    def load(self, template_id: str) -> ReplayTemplate:
        path = self._directory / f"{template_id}.json"
        if not path.is_file():
            raise FileNotFoundError(template_id)
        template = load_template_file(path)
        if template.id != template_id:
            raise ValueError(
                f"template id mismatch: file {path.name} declares {template.id}"
            )
        return template

    def list(self) -> list[ReplayTemplate]:
        templates: list[ReplayTemplate] = []
        for path in self._paths():
            template = load_template_file(path)
            if template.id != path.stem:
                raise ValueError(f"template id mismatch: {path.name}")
            templates.append(template)
        return templates
