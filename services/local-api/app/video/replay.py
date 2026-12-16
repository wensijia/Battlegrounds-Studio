"""Full-replay timeline planning and FFmpeg rendering.

The body always keeps the complete recording. Opening, interaction and outro
cards are generated from the externalised template, so no third-party artwork
is required and no game content is removed.
"""

from __future__ import annotations

import contextlib
import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from app.analysis.speed_plan import PlaybackPlan
from app.core.errors import ValidationError
from app.core.logging import get_logger
from app.core.tooling import resolve_tool
from app.video import graphics
from app.video.encoder import EncoderSelector
from app.video.ffmpeg import (
    CancelCallback,
    ProgressCallback,
    RenderCancelled,
    RenderError,
    run_ffmpeg,
)
from app.video.style import (
    AUDIO_SUFFIXES,
    FULL_REPLAY_TEMPLATE_ID,
    IMAGE_SUFFIXES,
    VIDEO_SUFFIXES,
    OutputSpec,
    ReplayTemplate,
    TextLine,
    resolve_media_path,
)
from app.video.timeline import SourceSpec

if TYPE_CHECKING:
    from app.models.game import GameSession, Recording

REPLAY_TIMELINE_VERSION = "2.0"

# Windows rejects command lines longer than 32767 characters. Long speed-ramp
# graphs are passed through -filter_complex_script instead.
FILTER_INLINE_LIMIT = 16000

logger = get_logger(__name__)

_LOUDNORM_JSON = re.compile(r'\{[^{}]*"input_i"[^{}]*\}', re.DOTALL)

_SIZE_TIERS: tuple[tuple[int, int], ...] = (
    (1080, 1920),
    (720, 1280),
    (480, 854),
    (360, 640),
)


def _filter_args(filters: list[str], script_path: Path | None) -> list[str]:
    """Pass the filter graph inline or through a script file when it gets long."""
    graph = ";".join(filters)
    if script_path is not None and len(graph) > FILTER_INLINE_LIMIT:
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script_path.write_text(graph, encoding="utf-8")
        return ["-filter_complex_script", str(script_path)]
    return ["-filter_complex", graph]


def _even(value: int) -> int:
    value = max(2, int(value))
    return value - (value % 2)


def resolve_output_size(source: SourceSpec, output: OutputSpec) -> tuple[int, int]:
    """Pick an honest 16:9 output size that never claims a higher source tier.

    A 720p recording is rendered at 1280x720 and a 360p test source stays at
    640x360 unless ``allow_upscale`` is explicitly enabled.
    """
    limit = output.height if output.allow_upscale else min(output.height, source.height)
    for tier_height, tier_width in _SIZE_TIERS:
        if limit >= tier_height:
            return _even(min(tier_width, output.width)), _even(tier_height)
    return _even(min(source.width, output.width)), _even(min(source.height, output.height))


def format_duration(duration_ms: int) -> str:
    minutes, seconds = divmod(max(0, duration_ms) // 1000, 60)
    return f"{minutes} 分 {seconds:02d} 秒"


class ReplaySegment(BaseModel):
    kind: Literal["OPENING", "BODY", "INTERACTION", "OUTRO"]
    start_ms: int = Field(ge=0)
    duration_ms: int = Field(gt=0)
    source: str | None = None
    detail: str = ""
    source_start_ms: int | None = Field(default=None, ge=0)
    source_end_ms: int | None = Field(default=None, ge=0)
    speed: float = Field(default=1.0, gt=0.0, le=8.0)
    segment_type: str = "BODY"
    protected: bool = False
    protection_reason: str | None = None
    speed_reason: str | None = None
    event_refs: list[str] = Field(default_factory=list)


class AudioTrackPlan(BaseModel):
    id: str
    kind: str
    path: str | None = None
    volume: float = Field(ge=0.0, le=2.0)
    start_ms: int = Field(ge=0)
    end_ms: int | None = None
    fade_in_ms: int = Field(ge=0)
    fade_out_ms: int = Field(ge=0)
    loop: bool = False
    ducking: bool = False


class ReplayPlan(BaseModel):
    version: str = REPLAY_TIMELINE_VERSION
    template: str = FULL_REPLAY_TEMPLATE_ID
    template_version: str
    task_type: str = "FULL_MATCH"
    session_id: str
    profile_id: str
    orientation: str = "LANDSCAPE"
    width: int = Field(ge=2)
    height: int = Field(ge=2)
    fps: int = Field(ge=24, le=60)
    source: SourceSpec
    segments: list[ReplaySegment] = Field(min_length=1)
    audio_tracks: list[AudioTrackPlan] = Field(default_factory=list)
    hud: dict[str, Any] = Field(default_factory=dict)
    placeholders: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    title: str
    subtitle: str
    output: dict[str, Any] = Field(default_factory=dict)
    speed_plan: dict[str, Any] | None = None
    created_at: datetime

    def total_duration_ms(self) -> int:
        return sum(segment.duration_ms for segment in self.segments)

    def segment(self, kind: str) -> ReplaySegment | None:
        return next((item for item in self.segments if item.kind == kind), None)

    def segments_of(self, kind: str) -> list[ReplaySegment]:
        return [item for item in self.segments if item.kind == kind]

    @property
    def opening_ms(self) -> int:
        segment = self.segment("OPENING")
        return segment.duration_ms if segment else 0

    @property
    def body_segments(self) -> list[ReplaySegment]:
        return self.segments_of("BODY")

    @property
    def body_ms(self) -> int:
        return sum(segment.duration_ms for segment in self.body_segments)

    @property
    def interaction_ms(self) -> int:
        segment = self.segment("INTERACTION")
        return segment.duration_ms if segment else 0

    @property
    def has_audio_content(self) -> bool:
        for track in self.audio_tracks:
            if track.kind == "source":
                if self.source.has_audio:
                    return True
            elif track.path:
                return True
        return False

    def output_to_source_ms(self, output_ms: int) -> int:
        for segment in self.body_segments:
            if segment.start_ms <= output_ms < segment.start_ms + segment.duration_ms:
                source_start = segment.source_start_ms or 0
                offset = (output_ms - segment.start_ms) * segment.speed
                return min(
                    segment.source_end_ms or source_start,
                    source_start + int(round(offset)),
                )
        body = self.body_segments
        if body and output_ms >= body[-1].start_ms + body[-1].duration_ms:
            return body[-1].source_end_ms or self.source.duration_ms
        return 0

    def source_to_output_ms(self, source_ms: int) -> int:
        for segment in self.body_segments:
            start = segment.source_start_ms or 0
            end = segment.source_end_ms or self.source.duration_ms
            if start <= source_ms < end:
                offset = (source_ms - start) / max(segment.speed, 0.01)
                return segment.start_ms + int(round(offset))
        body = self.body_segments
        if body and source_ms >= (body[-1].source_end_ms or self.source.duration_ms):
            return body[-1].start_ms + body[-1].duration_ms
        return self.opening_ms

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def _placeholders(
    session: GameSession,
    source: SourceSpec,
    player_name: str | None,
    output_duration_ms: int | None = None,
) -> dict[str, str]:
    started = session.started_at or datetime.now()
    rank_line = f"第 {session.result_rank} 名" if session.result_rank else "排名待确认"
    hero = session.hero_name or session.hero_id or "酒馆战棋"
    return {
        "hero": hero,
        "rank": str(session.result_rank) if session.result_rank else "?",
        "rank_line": rank_line,
        "date": started.strftime("%Y-%m-%d"),
        "time": started.strftime("%H:%M"),
        "match_no": f"对局 {session.id[-6:].upper()}",
        "session_id": session.id,
        "player": (player_name or "Battlegrounds Studio").strip() or "Battlegrounds Studio",
        "duration": format_duration(
            output_duration_ms if output_duration_ms is not None else source.duration_ms
        ),
    }


def _resolve_audio_tracks(
    template: ReplayTemplate,
    source: SourceSpec,
    total_ms: int,
    warnings: list[str],
) -> list[AudioTrackPlan]:
    plans: list[AudioTrackPlan] = []
    for track in template.audio.tracks:
        if not track.enabled:
            continue
        if track.kind == "source":
            if not source.has_audio:
                warnings.append("原始录像没有音轨，成片使用静音游戏音轨。")
            plans.append(
                AudioTrackPlan(
                    id=track.id,
                    kind=track.kind,
                    path=None,
                    volume=track.volume,
                    start_ms=track.start_ms,
                    end_ms=total_ms,
                    fade_in_ms=track.fade_in_ms,
                    fade_out_ms=track.fade_out_ms,
                    loop=False,
                    ducking=track.ducking,
                )
            )
            continue
        if not track.path:
            raise ValidationError(
                f"音轨 {track.id} 未配置文件", code="AUDIO_TRACK_MISSING"
            )
        try:
            path = resolve_media_path(track.path, AUDIO_SUFFIXES)
        except ValueError as exc:
            raise ValidationError(
                f"音轨 {track.id}: {exc}", code="AUDIO_TRACK_MISSING"
            ) from exc
        if track.start_ms >= total_ms:
            warnings.append(f"音轨 {track.id} 起始时间超出成片长度，已跳过。")
            continue
        end_ms = min(track.end_ms or total_ms, total_ms)
        if end_ms <= track.start_ms:
            warnings.append(f"音轨 {track.id} 结束时间早于起始时间，已跳过。")
            continue
        plans.append(
            AudioTrackPlan(
                id=track.id,
                kind=track.kind,
                path=str(path),
                volume=track.volume,
                start_ms=track.start_ms,
                end_ms=end_ms,
                fade_in_ms=track.fade_in_ms,
                fade_out_ms=track.fade_out_ms,
                loop=track.loop,
                ducking=track.ducking,
            )
        )
    return plans


def build_replay_plan(
    *,
    session: GameSession,
    recording: Recording,
    source: SourceSpec,
    template: ReplayTemplate,
    player_name: str | None = None,
    playback_plan: PlaybackPlan | None = None,
) -> ReplayPlan:
    width, height = resolve_output_size(source, template.output)
    warnings: list[str] = []
    segments: list[ReplaySegment] = []
    cursor = 0

    if template.opening.enabled:
        segments.append(
            ReplaySegment(
                kind="OPENING",
                start_ms=cursor,
                duration_ms=template.opening.duration_ms,
                detail="开场包装：游戏画面背景 + 可配置文字与品牌",
            )
        )
        cursor += template.opening.duration_ms

    if playback_plan is not None and playback_plan.segments:
        cursor = template.opening.duration_ms if template.opening.enabled else 0
        for item in playback_plan.segments:
            duration = max(
                1,
                int(round((item.source_end_ms - item.source_start_ms) / item.speed)),
            )
            segments.append(
                ReplaySegment(
                    kind="BODY",
                    start_ms=cursor,
                    duration_ms=duration,
                    source=source.path,
                    detail=f"{item.segment_type} · {item.speed:g}x",
                    source_start_ms=item.source_start_ms,
                    source_end_ms=item.source_end_ms,
                    speed=item.speed,
                    segment_type=item.segment_type,
                    protected=item.protected,
                    protection_reason=item.protection_reason,
                    speed_reason=item.speed_reason,
                    event_refs=list(item.event_refs),
                )
            )
            cursor += duration
    else:
        if template.speed.active:
            warnings.append("缺少变速规划，主体按 1.0x 原速渲染。")
        if template.time_splice.enabled:
            warnings.append("缺少时间段拼接规划，主体按完整原速渲染。")
        body_ms = max(1, source.duration_ms)
        segments.append(
            ReplaySegment(
                kind="BODY",
                start_ms=cursor,
                duration_ms=body_ms,
                source=source.path,
                source_start_ms=0,
                source_end_ms=body_ms,
                detail="完整对局录像：固定机位、全屏、保留游戏原生 UI",
            )
        )
        cursor += body_ms

    if template.interaction.enabled:
        segments.append(
            ReplaySegment(
                kind="INTERACTION",
                start_ms=cursor,
                duration_ms=template.interaction.duration_ms,
                detail="互动引导文字",
            )
        )
        cursor += template.interaction.duration_ms

    if template.outro.active:
        if template.outro.mode in {"image", "video"}:
            suffixes = IMAGE_SUFFIXES if template.outro.mode == "image" else VIDEO_SUFFIXES
            try:
                resolve_media_path(template.outro.asset_path or "", suffixes)
            except ValueError as exc:
                raise ValidationError(
                    f"片尾素材不可用: {exc}", code="OUTRO_ASSET_MISSING"
                ) from exc
        segments.append(
            ReplaySegment(
                kind="OUTRO",
                start_ms=cursor,
                duration_ms=template.outro.duration_ms,
                detail=f"片尾素材（{template.outro.mode}）",
            )
        )
        cursor += template.outro.duration_ms

    total_ms = cursor
    if template.opening.brand_image:
        try:
            resolve_media_path(template.opening.brand_image, IMAGE_SUFFIXES)
        except ValueError as exc:
            raise ValidationError(
                f"品牌图片不可用: {exc}", code="BRAND_IMAGE_MISSING"
            ) from exc

    audio_tracks = _resolve_audio_tracks(template, source, total_ms, warnings)
    placeholders = _placeholders(session, source, player_name, total_ms)
    started = session.started_at or recording.started_at or datetime.now()
    rank_suffix = f" · 第 {session.result_rank} 名" if session.result_rank else ""
    title = f"完整对局 · {placeholders['hero']}{rank_suffix}"
    subtitle = f"{started.strftime('%Y-%m-%d %H:%M')} · {template.name}"

    return ReplayPlan(
        template=template.id,
        template_version=template.version,
        session_id=session.id,
        profile_id=session.profile_id,
        width=width,
        height=height,
        fps=template.output.fps,
        source=source,
        segments=segments,
        audio_tracks=audio_tracks,
        hud=_hud_payload(template, placeholders),
        placeholders=placeholders,
        warnings=warnings,
        title=title,
        subtitle=subtitle,
        output={
            "container": template.output.container,
            "video_codec": template.output.video_codec,
            "width": width,
            "height": height,
            "fps": template.output.fps,
            "video_bitrate_mbps": template.output.video_bitrate_mbps,
            "max_bitrate_mbps": template.output.max_bitrate_mbps,
            "audio_bitrate": template.audio.bitrate,
            "audio_sample_rate": template.audio.sample_rate,
            "target_lufs": template.audio.target_lufs,
            "true_peak_db": template.audio.true_peak_db,
            "fade_to_black_ms": template.output.fade_to_black_ms,
        },
        speed_plan=playback_plan.model_dump(mode="json") if playback_plan else None,
        created_at=datetime.now().astimezone(),
    )


def _hud_payload(template: ReplayTemplate, placeholders: dict[str, str]) -> dict[str, Any]:
    if not template.hud.enabled:
        return {"enabled": False}
    lines: list[str] = []
    fields = template.hud.fields
    if fields.nickname:
        lines.append(placeholders["player"])
    if fields.date:
        lines.append(placeholders["date"])
    if fields.match_no:
        lines.append(placeholders["match_no"])
    if fields.brand:
        lines.append("BATTLEGROUNDS STUDIO")
    return {
        "enabled": bool(lines),
        "position": template.hud.position,
        "opacity": template.hud.opacity,
        "lines": lines,
    }


@dataclass(slots=True)
class ReplayAssets:
    opening_background: Path | None = None
    opening_text: Path | None = None
    interaction_background: Path | None = None
    interaction_text: Path | None = None
    hud: Path | None = None
    outro_still: Path | None = None
    outro_video: Path | None = None


def _fill(text: str, placeholders: dict[str, str]) -> str:
    result = text
    for key, value in placeholders.items():
        result = result.replace("{" + key + "}", value)
    return result


def _filled_lines(lines: list[TextLine], placeholders: dict[str, str]) -> list[TextLine]:
    return [line.model_copy(update={"text": _fill(line.text, placeholders)}) for line in lines]


def prepare_replay_assets(
    plan: ReplayPlan,
    template: ReplayTemplate,
    work_dir: Path,
) -> ReplayAssets:
    work_dir.mkdir(parents=True, exist_ok=True)
    assets = ReplayAssets()
    source = Path(plan.source.path)
    body_end_ms = max(
        0,
        plan.output_to_source_ms(max(0, plan.opening_ms + plan.body_ms - 300)),
    )
    opening_frame = graphics.extract_frame(
        source, template.opening.background_frame_ms, work_dir / "frame-opening.png"
    )

    if template.opening.enabled:
        background_frame = opening_frame if template.opening.background == "game_frame" else None
        assets.opening_background = graphics.render_background(
            background_frame,
            plan.width,
            plan.height,
            dim=template.opening.dim,
            blur=template.opening.blur,
            color=template.opening.background_color,
            out=work_dir / "opening-bg.png",
        )
        brand = None
        if template.opening.brand_image:
            brand = resolve_media_path(template.opening.brand_image, IMAGE_SUFFIXES)
        assets.opening_text = graphics.render_text_overlay(
            _filled_lines(template.opening.lines, plan.placeholders),
            plan.width,
            plan.height,
            block_offset_y=template.opening.block_offset_y,
            brand=brand,
            brand_position=template.opening.brand_position,
            brand_width=template.opening.brand_width,
            brand_opacity=template.opening.brand_opacity,
            out=work_dir / "opening-text.png",
        )

    if template.interaction.enabled:
        interaction_frame = graphics.extract_frame(
            source, body_end_ms, work_dir / "frame-interaction.png"
        )
        background_frame = (
            interaction_frame if template.interaction.background == "last_frame" else None
        )
        assets.interaction_background = graphics.render_background(
            background_frame or opening_frame,
            plan.width,
            plan.height,
            dim=template.interaction.dim,
            blur=template.interaction.blur,
            color=template.interaction.background_color,
            out=work_dir / "interaction-bg.png",
        )
        assets.interaction_text = graphics.render_text_overlay(
            _filled_lines(template.interaction.lines, plan.placeholders),
            plan.width,
            plan.height,
            block_offset_y=template.interaction.block_offset_y,
            out=work_dir / "interaction-text.png",
        )

    if plan.hud.get("enabled"):
        assets.hud = graphics.render_hud(
            plan.width,
            plan.height,
            template.hud,
            list(plan.hud.get("lines") or []),
            out=work_dir / "hud.png",
        )

    if template.outro.active:
        if template.outro.mode == "image" and template.outro.asset_path:
            assets.outro_still = resolve_media_path(template.outro.asset_path, IMAGE_SUFFIXES)
        elif template.outro.mode == "video" and template.outro.asset_path:
            assets.outro_video = resolve_media_path(template.outro.asset_path, VIDEO_SUFFIXES)
        elif template.outro.mode == "generated":
            background = graphics.render_gradient(
                plan.width, plan.height, work_dir / "outro-bg.png"
            )
            text = graphics.render_text_overlay(
                _filled_lines(template.outro.lines, plan.placeholders)
                if template.outro.lines
                else [],
                plan.width,
                plan.height,
                out=work_dir / "outro-text.png",
            )
            assets.outro_still = graphics.combine_layers(
                background, text, work_dir / "outro.png"
            )
    return assets


def _fade_filters(
    fade_in_ms: int, fade_out_ms: int, duration_seconds: float, *, alpha: bool = False
) -> list[str]:
    suffix = ":alpha=1" if alpha else ""
    chain: list[str] = []
    if fade_in_ms > 0:
        chain.append(f"fade=t=in:st=0:d={fade_in_ms / 1000:.3f}{suffix}")
    if fade_out_ms > 0:
        start = max(0.0, duration_seconds - fade_out_ms / 1000)
        chain.append(f"fade=t=out:st={start:.3f}:d={fade_out_ms / 1000:.3f}{suffix}")
    return chain


def _atempo_filters(speed: float) -> list[str]:
    """Build a pitch-preserving tempo chain; atempo only accepts 0.5-2.0."""
    if abs(speed - 1.0) < 1e-6:
        return []
    chain: list[str] = []
    remaining = max(0.1, speed)
    while remaining > 2.0 + 1e-9:
        chain.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5 - 1e-9:
        chain.append("atempo=0.5")
        remaining /= 0.5
    if abs(remaining - 1.0) > 1e-6:
        chain.append(f"atempo={remaining:.6f}")
    return chain


def _audio_fade_filters(
    fade_in_ms: int,
    fade_out_ms: int,
    duration_seconds: float,
    *,
    offset_seconds: float = 0.0,
) -> list[str]:
    chain: list[str] = []
    if fade_in_ms > 0:
        chain.append(
            f"afade=t=in:st={offset_seconds:.3f}:d={fade_in_ms / 1000:.3f}"
        )
    if fade_out_ms > 0:
        start = max(
            offset_seconds,
            offset_seconds + duration_seconds - fade_out_ms / 1000,
        )
        chain.append(f"afade=t=out:st={start:.3f}:d={fade_out_ms / 1000:.3f}")
    return chain


def _encoder_args(encoder: str, spec: OutputSpec, height: int) -> list[str]:
    factor = height / 1080
    bitrate = max(2.0, round(spec.video_bitrate_mbps * factor, 2))
    maxrate = max(bitrate, round(spec.max_bitrate_mbps * factor, 2))
    profile = "high10" if spec.pixel_format.endswith("10le") else "high"
    common = [
        "-pix_fmt",
        spec.pixel_format,
        "-profile:v",
        profile,
        "-g",
        str(max(1, spec.fps * 2)),
        "-b:v",
        f"{bitrate:g}M",
        "-maxrate",
        f"{maxrate:g}M",
        "-bufsize",
        f"{maxrate * 2:g}M",
    ]
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-spatial_aq", "1", *common]
    return ["-c:v", "libx264", "-preset", "veryfast", *common]


def _hex_to_ffmpeg(color: str) -> str:
    return "0x" + color.lstrip("#").upper()


def _build_audio_chain(
    plan: ReplayPlan,
    template: ReplayTemplate,
    *,
    source_index: int,
    add_input: Callable[[list[str]], int],
    total_seconds: float,
    body_seconds: float,
) -> tuple[list[str], str]:
    """Build the independent audio tracks and return the mixed label."""
    filters: list[str] = []
    sample_rate = template.audio.sample_rate
    game_label: str | None = None
    source_plan = next(
        (track for track in plan.audio_tracks if track.kind == "source"), None
    )
    if source_plan is not None:
        if plan.source.has_audio:
            delay_ms = plan.opening_ms + source_plan.start_ms
            body_items = plan.body_segments
            segmented = len(body_items) > 1 or any(
                abs(item.speed - 1.0) > 1e-6 for item in body_items
            ) or any(
                (item.source_start_ms or 0) != 0
                or (item.source_end_ms or plan.source.duration_ms)
                != plan.source.duration_ms
                for item in body_items
            )
            if segmented:
                labels: list[str] = []
                for index, item in enumerate(body_items):
                    start_s = (item.source_start_ms or 0) / 1000
                    end_s = (item.source_end_ms or plan.source.duration_ms) / 1000
                    chain = [
                        f"atrim=start={start_s:.3f}:end={end_s:.3f}",
                        *_atempo_filters(item.speed),
                        "asetpts=PTS-STARTPTS",
                        f"aresample={sample_rate}",
                        "aformat=sample_fmts=fltp:channel_layouts=stereo",
                    ]
                    gain = template.speed.audio.gain_for(item.speed)
                    if abs(gain - 1.0) > 1e-6:
                        chain.append(f"volume={gain:.4f}")
                    label = f"gseg{index}"
                    filters.append(
                        f"[{source_index}:a]" + ",".join(chain) + f"[{label}]"
                    )
                    labels.append(label)
                if len(labels) == 1:
                    filters.append(f"[{labels[0]}]anull[gbody]")
                else:
                    filters.append(
                        "".join(f"[{label}]" for label in labels)
                        + f"concat=n={len(labels)}:v=0:a=1[gbody]"
                    )
                tail_chain: list[str] = []
                if abs(source_plan.volume - 1.0) > 1e-6:
                    tail_chain.append(f"volume={source_plan.volume:.3f}")
                if delay_ms:
                    tail_chain.append(f"adelay={delay_ms}:all=1")
                tail_chain += _audio_fade_filters(
                    source_plan.fade_in_ms,
                    source_plan.fade_out_ms,
                    body_seconds,
                    offset_seconds=delay_ms / 1000,
                )
                filters.append(
                    "[gbody]"
                    + (",".join(tail_chain) + "," if tail_chain else "")
                    + f"apad,atrim=duration={total_seconds:.3f}[game]"
                )
            else:
                chain = [
                    f"aresample={sample_rate}",
                    "aformat=sample_fmts=fltp:channel_layouts=stereo",
                    f"volume={source_plan.volume:.3f}",
                ]
                if delay_ms:
                    chain.append(f"adelay={delay_ms}:all=1")
                chain += _audio_fade_filters(
                    source_plan.fade_in_ms,
                    source_plan.fade_out_ms,
                    body_seconds,
                    offset_seconds=delay_ms / 1000,
                )
                filters.append(
                    f"[{source_index}:a]" + ",".join(chain) + f",apad,"
                    f"atrim=duration={total_seconds:.3f}[game]"
                )
        else:
            silence_index = add_input(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    f"anullsrc=channel_layout=stereo:sample_rate={sample_rate}",
                    "-t",
                    f"{total_seconds:.3f}",
                ]
            )
            filters.append(
                f"[{silence_index}:a]atrim=duration={total_seconds:.3f}[game]"
            )
        game_label = "game"

    bgm_labels: list[str] = []
    duck_candidates = False
    for index, track in enumerate(
        [item for item in plan.audio_tracks if item.kind != "source"]
    ):
        if not track.path:
            continue
        prefix = ["-stream_loop", "-1"] if track.loop else []
        track_index = add_input([*prefix, "-i", track.path])
        start_seconds = track.start_ms / 1000
        end_seconds = (
            min(track.end_ms or plan.total_duration_ms(), plan.total_duration_ms()) / 1000
        )
        duration_seconds = max(0.05, end_seconds - start_seconds)
        chain = [
            f"aresample={sample_rate}",
            "aformat=sample_fmts=fltp:channel_layouts=stereo",
            f"atrim=duration={duration_seconds:.3f}",
            "asetpts=PTS-STARTPTS",
            f"volume={track.volume:.3f}",
        ]
        chain += _audio_fade_filters(
            track.fade_in_ms, track.fade_out_ms, duration_seconds
        )
        if track.start_ms > 0:
            chain.append(f"adelay={track.start_ms}:all=1")
        chain.append("apad")
        chain.append(f"atrim=duration={total_seconds:.3f}")
        label = f"track{index}"
        filters.append(f"[{track_index}:a]" + ",".join(chain) + f"[{label}]")
        bgm_labels.append(label)
        duck_candidates = duck_candidates or track.ducking

    bgm_label: str | None = None
    if len(bgm_labels) == 1:
        bgm_label = bgm_labels[0]
    elif len(bgm_labels) > 1:
        filters.append(
            "".join(f"[{label}]" for label in bgm_labels)
            + f"amix=inputs={len(bgm_labels)}:duration=longest:normalize=0[bgmmix]"
        )
        filters.append(f"[bgmmix]apad,atrim=duration={total_seconds:.3f}[bgm]")
        bgm_label = "bgm"

    ducking = template.audio.ducking
    if bgm_label and game_label and duck_candidates and ducking.enabled:
        filters.append(f"[{game_label}]asplit=2[game_main][game_sc]")
        filters.append(
            f"[{bgm_label}][game_sc]sidechaincompress="
            f"threshold={ducking.threshold:.3f}:ratio={ducking.ratio:.2f}:"
            f"attack={ducking.attack_ms}:release={ducking.release_ms}[bgmduck]"
        )
        game_label = "game_main"
        bgm_label = "bgmduck"

    if game_label and bgm_label:
        filters.append(
            f"[{game_label}][{bgm_label}]amix=inputs=2:duration=longest:"
            f"normalize=0[mixed]"
        )
        return filters, "mixed"
    if game_label:
        return filters, game_label
    if bgm_label:
        return filters, bgm_label
    silence_index = add_input(
        [
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=channel_layout=stereo:sample_rate={sample_rate}",
            "-t",
            f"{total_seconds:.3f}",
        ]
    )
    filters.append(f"[{silence_index}:a]atrim=duration={total_seconds:.3f}[silence]")
    return filters, "silence"


def build_measure_args(
    plan: ReplayPlan,
    template: ReplayTemplate,
    *,
    work_dir: Path | None = None,
) -> list[str]:
    """Audio-only pass used for two-pass loudness normalisation."""
    ffmpeg = resolve_tool("ffmpeg")
    if ffmpeg is None:
        raise RenderError("FFmpeg is not installed", code="FFMPEG_NOT_FOUND")
    total_seconds = plan.total_duration_ms() / 1000
    body_seconds = plan.body_ms / 1000
    inputs: list[list[str]] = []

    def add_input(command: list[str]) -> int:
        inputs.append(command)
        return len(inputs) - 1

    source_index = add_input(["-i", plan.source.path])
    filters, mixed = _build_audio_chain(
        plan,
        template,
        source_index=source_index,
        add_input=add_input,
        total_seconds=total_seconds,
        body_seconds=body_seconds,
    )
    filters.append(
        f"[{mixed}]" + _measurement_filter(template)
        + f",aresample={template.audio.sample_rate}[a]"
    )
    args = [ffmpeg, "-y", "-hide_banner", "-loglevel", "info", "-nostats"]
    for command in inputs:
        args += command
    args += _filter_args(
        filters, work_dir / "measure-filter.txt" if work_dir else None
    )
    args += [
        "-map",
        "[a]",
        "-t",
        f"{total_seconds:.3f}",
        "-f",
        "null",
        "-",
    ]
    return args


def build_replay_args(
    plan: ReplayPlan,
    template: ReplayTemplate,
    assets: ReplayAssets,
    output: Path,
    *,
    encoder: str,
    loudnorm_filter: str | None = None,
    normalize_audio: bool = True,
) -> list[str]:
    ffmpeg = resolve_tool("ffmpeg")
    if ffmpeg is None:
        raise RenderError("FFmpeg is not installed", code="FFMPEG_NOT_FOUND")

    width, height, fps = plan.width, plan.height, plan.fps
    total_seconds = plan.total_duration_ms() / 1000
    body_seconds = plan.body_ms / 1000
    inputs: list[list[str]] = []
    filters: list[str] = []

    def add_input(command: list[str]) -> int:
        inputs.append(command)
        return len(inputs) - 1

    def still_input(path: Path, duration_seconds: float) -> int:
        return add_input(
            [
                "-loop",
                "1",
                "-framerate",
                str(fps),
                "-t",
                f"{duration_seconds:.3f}",
                "-i",
                str(path),
            ]
        )

    pad = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:"
        f"color={_hex_to_ffmpeg(template.body.background_color)},setsar=1"
    )

    source_index = add_input(["-i", plan.source.path])
    body_items = plan.body_segments
    if not body_items:
        raise RenderError("Replay plan has no body segment", code="TIMELINE_INVALID")
    body_labels: list[str] = []
    if len(body_items) == 1:
        item = body_items[0]
        start_s = (item.source_start_ms or 0) / 1000
        end_s = (item.source_end_ms or plan.source.duration_ms) / 1000
        filters.append(
            f"[{source_index}:v]{pad},fps={fps},format=yuv420p,"
            f"trim=start={start_s:.3f}:end={end_s:.3f},"
            f"setpts=(PTS-STARTPTS)/{item.speed:g},fps={fps},"
            "format=yuv420p[bodyseg0]"
        )
        body_labels.append("bodyseg0")
    else:
        filters.append(
            f"[{source_index}:v]{pad},fps={fps},format=yuv420p,"
            f"split={len(body_items)}"
            + "".join(f"[bsrc{index}]" for index in range(len(body_items)))
        )
        for index, item in enumerate(body_items):
            start_s = (item.source_start_ms or 0) / 1000
            end_s = (item.source_end_ms or plan.source.duration_ms) / 1000
            label = f"bodyseg{index}"
            filters.append(
                f"[bsrc{index}]trim=start={start_s:.3f}:end={end_s:.3f},"
                f"setpts=(PTS-STARTPTS)/{item.speed:g},fps={fps},"
                f"format=yuv420p[{label}]"
            )
            body_labels.append(label)
        filters.append(
            "".join(f"[{label}]" for label in body_labels)
            + f"concat=n={len(body_labels)}:v=1:a=0[bodycat]"
        )
        body_labels = ["bodycat"]

    body_label = body_labels[0]
    if assets.hud is not None:
        hud_index = still_input(assets.hud, body_seconds)
        filters.append(
            f"[{body_label}][{hud_index}:v]overlay=0:0:format=auto[bodyhud]"
        )
        body_label = "bodyhud"
    filters.append(f"[{body_label}]format=yuv420p[body]")

    segment_labels: list[str] = []

    opening = plan.segment("OPENING")
    if opening is not None and assets.opening_background and assets.opening_text:
        duration = opening.duration_ms / 1000
        bg_index = still_input(assets.opening_background, duration)
        text_index = still_input(assets.opening_text, duration)
        filters.append(
            f"[{bg_index}:v]scale={width}:{height},setsar=1,fps={fps},"
            f"format=yuv420p,trim=duration={duration:.3f},"
            f"setpts=PTS-STARTPTS[openingbg]"
        )
        text_chain = ["format=rgba", f"fps={fps}"]
        text_chain += _fade_filters(
            template.opening.fade_in_ms,
            template.opening.fade_out_ms,
            duration,
            alpha=True,
        )
        filters.append(f"[{text_index}:v]" + ",".join(text_chain) + "[openingtext]")
        filters.append(
            "[openingbg][openingtext]overlay=0:0:format=auto,format=yuv420p[opening]"
        )
        segment_labels.append("opening")

    segment_labels.append("body")

    interaction = plan.segment("INTERACTION")
    if (
        interaction is not None
        and assets.interaction_background
        and assets.interaction_text
    ):
        duration = interaction.duration_ms / 1000
        bg_index = still_input(assets.interaction_background, duration)
        text_index = still_input(assets.interaction_text, duration)
        filters.append(
            f"[{bg_index}:v]scale={width}:{height},setsar=1,fps={fps},"
            f"format=yuv420p,trim=duration={duration:.3f},"
            f"setpts=PTS-STARTPTS[interactionbg]"
        )
        text_chain = ["format=rgba", f"fps={fps}"]
        text_chain += _fade_filters(
            template.interaction.fade_in_ms,
            template.interaction.fade_out_ms,
            duration,
            alpha=True,
        )
        filters.append(f"[{text_index}:v]" + ",".join(text_chain) + "[interactiontext]")
        filters.append(
            "[interactionbg][interactiontext]overlay=0:0:format=auto,"
            "format=yuv420p[interaction]"
        )
        segment_labels.append("interaction")

    outro = plan.segment("OUTRO")
    if outro is not None:
        duration = outro.duration_ms / 1000
        if assets.outro_video is not None:
            video_index = add_input(["-i", str(assets.outro_video)])
            filters.append(
                f"[{video_index}:v]{pad},fps={fps},format=yuv420p,"
                f"trim=duration={duration:.3f},setpts=PTS-STARTPTS[outro]"
            )
        elif assets.outro_still is not None:
            still_index = still_input(assets.outro_still, duration)
            filters.append(
                f"[{still_index}:v]{pad},fps={fps},format=yuv420p,"
                f"trim=duration={duration:.3f},setpts=PTS-STARTPTS[outro]"
            )
        if assets.outro_still is not None or assets.outro_video is not None:
            segment_labels.append("outro")

    filters.append(
        "".join(f"[{label}]" for label in segment_labels)
        + f"concat=n={len(segment_labels)}:v=1:a=0[joined]"
    )
    if template.output.fade_to_black_ms > 0:
        fade_start = max(0.0, total_seconds - template.output.fade_to_black_ms / 1000)
        filters.append(
            f"[joined]fade=t=out:st={fade_start:.3f}:"
            f"d={template.output.fade_to_black_ms / 1000:.3f}[v]"
        )
    else:
        filters.append("[joined]null[v]")

    sample_rate = template.audio.sample_rate
    audio_filters, mixed = _build_audio_chain(
        plan,
        template,
        source_index=source_index,
        add_input=add_input,
        total_seconds=total_seconds,
        body_seconds=body_seconds,
    )
    filters.extend(audio_filters)

    if normalize_audio:
        audio_tail = (
            loudnorm_filter
            or (
                f"loudnorm=I={template.audio.target_lufs:g}:"
                f"TP={template.audio.true_peak_db:g}:LRA={template.audio.lra:g}"
            )
        ) + _limiter_filter(template)
    else:
        audio_tail = "anull"
    filters.append(f"[{mixed}]" + audio_tail + f",aresample={sample_rate}[a]")

    args = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostats",
    ]
    for command in inputs:
        args += command
    args += _filter_args(filters, output.parent / "filter_complex.txt")
    args += ["-t", f"{total_seconds:.3f}"]
    args += ["-map", "[v]", "-map", "[a]"]
    args += _encoder_args(encoder, template.output, plan.height)
    args += [
        "-c:a",
        "aac",
        "-b:a",
        template.audio.bitrate,
        "-ar",
        str(sample_rate),
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        "-progress",
        "pipe:1",
        str(output),
    ]
    return args


def _limiter_filter(template: ReplayTemplate) -> str:
    """Safety limiter that keeps the encoded true peak at or below the target.

    ``loudnorm`` targets true peak on the pre-encode signal; AAC encoding and
    resampling can overshoot it by roughly 1 dB. Limiting 1.5 dB under the
    template target leaves enough headroom for the encoded file to stay below
    it, which is what QC measures.
    """
    ceiling = 10 ** ((template.audio.true_peak_db - 1.5) / 20)
    return (
        f",alimiter=limit={ceiling:.4f}:attack=5:release=50:level=false"
    )


def _measurement_filter(template: ReplayTemplate) -> str:
    return (
        f"loudnorm=I={template.audio.target_lufs:g}:"
        f"TP={template.audio.true_peak_db:g}:LRA={template.audio.lra:g}:"
        "print_format=json"
    )


def _two_pass_filter(
    template: ReplayTemplate, measured: dict[str, str]
) -> str | None:
    keys = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    if any(key not in measured for key in keys):
        return None
    return (
        f"loudnorm=I={template.audio.target_lufs:g}:"
        f"TP={template.audio.true_peak_db:g}:LRA={template.audio.lra:g}:"
        f"measured_I={measured['input_i']}:"
        f"measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:"
        f"measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true"
    )


def _measure_loudness(args: list[str], log_path: Path) -> dict[str, str] | None:
    try:
        completed = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1800,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    with contextlib.suppress(OSError):
        log_path.write_text(completed.stderr or "", encoding="utf-8")
    if completed.returncode != 0:
        return None
    matches = _LOUDNORM_JSON.findall(completed.stderr or "")
    if not matches:
        return None
    with contextlib.suppress(json.JSONDecodeError):
        return json.loads(matches[-1])
    return None


@dataclass(slots=True)
class ReplayRenderResult:
    path: Path
    duration_ms: int
    elapsed_seconds: float
    encoder: str


def render_replay(
    plan: ReplayPlan,
    template: ReplayTemplate,
    assets: ReplayAssets,
    output: Path,
    *,
    work_dir: Path,
    encoder_selector: EncoderSelector,
    on_progress: ProgressCallback | None = None,
    is_cancelled: CancelCallback | None = None,
    timeout_seconds: float | None = None,
) -> ReplayRenderResult:
    output.parent.mkdir(parents=True, exist_ok=True)
    encoders = [encoder_selector.resolve(template.output)]
    fallback = template.output.fallback_encoder
    if encoders[0] != fallback:
        encoders.append(fallback)

    normalize_audio = plan.has_audio_content
    measured = None
    loudnorm_filter = None
    if normalize_audio:
        measured = _measure_loudness(
            build_measure_args(plan, template, work_dir=work_dir),
            work_dir / "loudnorm.json",
        )
        loudnorm_filter = _two_pass_filter(template, measured) if measured else None
        if loudnorm_filter is None:
            logger.warning("loudnorm_measurement_unavailable", session_id=plan.session_id)
    else:
        logger.info("silent_audio_render", session_id=plan.session_id)
    if is_cancelled and is_cancelled():
        raise RenderCancelled()

    last_error: RenderError | None = None
    for encoder in encoders:
        args = build_replay_args(
            plan,
            template,
            assets,
            output,
            encoder=encoder,
            loudnorm_filter=loudnorm_filter,
            normalize_audio=normalize_audio,
        )
        try:
            elapsed = run_ffmpeg(
                args,
                output=output,
                expected_ms=plan.total_duration_ms(),
                log_path=work_dir / f"ffmpeg-{encoder}.log",
                on_progress=on_progress,
                is_cancelled=is_cancelled,
                timeout_seconds=timeout_seconds,
                cwd=work_dir,
            )
            return ReplayRenderResult(
                path=output,
                duration_ms=plan.total_duration_ms(),
                elapsed_seconds=elapsed,
                encoder=encoder,
            )
        except RenderCancelled:
            raise
        except RenderError as exc:
            last_error = exc
            if encoder == encoders[-1]:
                raise
    raise last_error or RenderError("Render failed", code="RENDER_FAILED")
