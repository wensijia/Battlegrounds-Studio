from __future__ import annotations

import contextlib
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.core.tooling import resolve_tool
from app.video.timeline import TimelineDocument


class RenderError(RuntimeError):
    def __init__(self, message: str, code: str = "RENDER_FAILED") -> None:
        super().__init__(message)
        self.code = code


class RenderCancelled(RenderError):
    def __init__(self) -> None:
        super().__init__("Render cancelled", code="RENDER_CANCELLED")


@dataclass(slots=True)
class RenderResult:
    path: Path
    duration_ms: int
    elapsed_seconds: float


ProgressCallback = Callable[[float, str], None]
CancelCallback = Callable[[], bool]


def build_filter(document: TimelineDocument, ass_name: str = "subtitles.ass") -> str:
    width, height = document.width, document.height
    fps = document.fps
    if document.orientation.value == "PORTRAIT":
        return (
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},gblur=sigma=28[b];"
            f"[fg]scale={width}:{height}:force_original_aspect_ratio=decrease[f];"
            f"[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={fps},ass={ass_name}[v]"
        )
    return (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,"
        f"fps={fps},ass={ass_name}[v]"
    )


def build_args(
    document: TimelineDocument,
    output: Path,
    ass_name: str = "subtitles.ass",
) -> list[str]:
    ffmpeg = resolve_tool("ffmpeg")
    if ffmpeg is None:
        raise RenderError("FFmpeg is not installed", code="FFMPEG_NOT_FOUND")
    clip = document.clips[0]
    duration_seconds = max(0.2, clip.duration_ms / 1000)
    start_seconds = clip.start_ms / 1000
    audio_label = "0:a"
    args = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    if document.source.has_audio:
        args += ["-ss", f"{start_seconds:.3f}", "-i", document.source.path]
    else:
        args += ["-i", document.source.path]
        args += [
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
        ]
        audio_label = "1:a"

    filter_complex = build_filter(document, ass_name)
    filter_complex += f";[{audio_label}]loudnorm=I=-16:TP=-1.5:LRA=11[a]"
    args += [
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-t",
        f"{duration_seconds:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        "-progress",
        "pipe:1",
        "-nostats",
        str(output),
    ]
    return args


def run_ffmpeg(
    args: list[str],
    *,
    output: Path,
    expected_ms: int,
    log_path: Path,
    on_progress: ProgressCallback | None = None,
    is_cancelled: CancelCallback | None = None,
    timeout_seconds: float | None = None,
    cwd: Path | None = None,
) -> float:
    """Run a prepared FFmpeg command and report progress.

    Returns the elapsed wall-clock seconds. Raises :class:`RenderError` when
    FFmpeg fails, times out, or produces no usable file.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    timeout = timeout_seconds or min(7200.0, max(300.0, expected_ms / 1000 * 5))
    started = time.monotonic()
    if on_progress:
        on_progress(0.02, "starting ffmpeg")
    with log_path.open("w", encoding="utf-8") as log_file:
        try:
            process = subprocess.Popen(
                args,
                cwd=str(cwd) if cwd is not None else None,
                stdout=subprocess.PIPE,
                stderr=log_file,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError as exc:
            raise RenderError(
                f"Cannot start FFmpeg: {exc}", code="FFMPEG_START_FAILED"
            ) from exc

        try:
            assert process.stdout is not None
            while True:
                if is_cancelled and is_cancelled():
                    process.kill()
                    raise RenderCancelled()
                line = process.stdout.readline()
                if line:
                    if line.startswith("out_time_ms="):
                        try:
                            out_ms = int(line.split("=", 1)[1].strip()) / 1000
                        except ValueError:
                            out_ms = 0
                        ratio = min(0.97, out_ms / max(1, expected_ms))
                        if on_progress:
                            on_progress(0.05 + ratio * 0.85, "encoding")
                    continue
                if process.poll() is not None:
                    break
                if time.monotonic() - started > timeout:
                    process.kill()
                    raise RenderError("FFmpeg timed out", code="RENDER_TIMEOUT")
            returncode = process.wait(timeout=30)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)

    if returncode != 0:
        tail = ""
        with contextlib.suppress(OSError):
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1200:]
        raise RenderError(f"FFmpeg failed ({returncode}): {tail}", code="FFMPEG_FAILED")
    if not output.is_file() or output.stat().st_size < 10_000:
        raise RenderError("FFmpeg produced no usable output", code="OUTPUT_INVALID")
    if on_progress:
        on_progress(0.95, "finalizing")
    return round(time.monotonic() - started, 2)


def render(
    document: TimelineDocument,
    output: Path,
    *,
    work_dir: Path,
    on_progress: ProgressCallback | None = None,
    is_cancelled: CancelCallback | None = None,
    timeout_seconds: float | None = None,
) -> RenderResult:
    work_dir.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    ass_name = "subtitles.ass"
    log_path = work_dir / "ffmpeg.log"
    args = build_args(document, output, ass_name)
    expected_ms = document.clips[0].duration_ms
    elapsed = run_ffmpeg(
        args,
        output=output,
        expected_ms=expected_ms,
        log_path=log_path,
        on_progress=on_progress,
        is_cancelled=is_cancelled,
        timeout_seconds=timeout_seconds,
        cwd=work_dir,
    )
    return RenderResult(path=output, duration_ms=expected_ms, elapsed_seconds=elapsed)
