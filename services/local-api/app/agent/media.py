from __future__ import annotations

import asyncio
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import UnavailableError
from app.core.logging import get_logger
from app.core.tooling import resolve_tool

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class VideoMetadata:
    duration_ms: int
    codec: str | None
    width: int | None
    height: int | None
    fps: float | None
    file_size: int
    playable: bool


@dataclass(frozen=True, slots=True)
class ProbeOutcome:
    """Probe result plus the reason a probe could not read the file."""

    metadata: VideoMetadata | None
    error: str | None


async def probe_video_detailed(
    path: Path, timeout_seconds: float = 30.0
) -> ProbeOutcome:
    ffprobe = resolve_tool("ffprobe")
    if ffprobe is None:
        return ProbeOutcome(
            None,
            "ffprobe was not found. Install FFmpeg or set BGS_FFPROBE_PATH.",
        )
    if not await asyncio.to_thread(path.is_file):
        return ProbeOutcome(None, f"{path} does not exist")
    command = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        completed = await asyncio.to_thread(
            subprocess.run,
            command,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (TimeoutError, OSError, subprocess.TimeoutExpired) as exc:
        return ProbeOutcome(None, f"ffprobe could not run on {path}: {exc}")
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()[-300:]
        return ProbeOutcome(
            None,
            f"ffprobe exited with code {completed.returncode} for {path}"
            + (f": {detail}" if detail else ""),
        )
    stdout = completed.stdout
    try:
        payload = json.loads(stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return ProbeOutcome(None, f"ffprobe returned invalid JSON for {path}")
    streams = payload.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    fmt = payload.get("format") or {}
    duration = float(fmt.get("duration") or 0.0)
    fps = None
    if video is not None:
        raw_rate = video.get("avg_frame_rate") or "0/0"
        try:
            num, _, den = raw_rate.partition("/")
            fps = round(float(num) / float(den), 3) if float(den) else None
        except (ValueError, ZeroDivisionError):
            fps = None
    try:
        size = (await asyncio.to_thread(path.stat)).st_size
    except OSError:
        size = 0
    return ProbeOutcome(
        VideoMetadata(
            duration_ms=int(duration * 1000),
            codec=video.get("codec_name") if video else None,
            width=video.get("width") if video else None,
            height=video.get("height") if video else None,
            fps=fps,
            file_size=size,
            playable=bool(video) and duration > 0,
        ),
        None,
    )


async def probe_video(path: Path, timeout_seconds: float = 30.0) -> VideoMetadata | None:
    outcome = await probe_video_detailed(path, timeout_seconds=timeout_seconds)
    if outcome.metadata is None:
        logger.debug("video_probe_failed", path=str(path), reason=outcome.error)
    return outcome.metadata


async def render_mock_recording(
    destination: Path, duration_seconds: float, timeout_seconds: float = 120.0
) -> VideoMetadata:
    ffmpeg = resolve_tool("ffmpeg")
    if ffmpeg is None:
        raise UnavailableError(
            "FFmpeg is required to render mock recordings",
            code="FFMPEG_NOT_FOUND",
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    seconds = max(1.0, min(duration_seconds, 60.0))
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=1280x720:rate=30",
        "-t",
        f"{seconds:.2f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(destination),
    ]
    try:
        completed = await asyncio.to_thread(
            subprocess.run,
            command,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (TimeoutError, OSError, subprocess.TimeoutExpired) as exc:
        raise UnavailableError(
            f"FFmpeg mock recording failed: {exc}",
            code="MOCK_RECORDING_FAILED",
        ) from exc
    if completed.returncode != 0:
        raise UnavailableError(
            "FFmpeg exited with an error: "
            + completed.stderr.decode("utf-8", errors="replace")[-500:],
            code="MOCK_RECORDING_FAILED",
        )
    metadata = await probe_video(destination)
    if metadata is None or not metadata.playable:
        raise UnavailableError(
            "Mock recording could not be validated", code="MOCK_RECORDING_INVALID"
        )
    return metadata
