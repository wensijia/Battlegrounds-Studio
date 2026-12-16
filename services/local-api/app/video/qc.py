from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from app.core.tooling import resolve_tool


class QualityCheckError(RuntimeError):
    pass


_LOUDNESS_RE = re.compile(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS")
_LRA_RE = re.compile(r"LRA:\s*(-?\d+(?:\.\d+)?)\s*LU")
_PEAK_RE = re.compile(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS")


def probe_media(path: Path, timeout_seconds: float = 60.0) -> dict[str, Any]:
    ffprobe = resolve_tool("ffprobe")
    if ffprobe is None:
        raise QualityCheckError("FFPROBE_NOT_FOUND")
    if not path.is_file():
        raise QualityCheckError("OUTPUT_MISSING")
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
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise QualityCheckError(f"PROBE_FAILED: {exc}") from exc
    if completed.returncode != 0:
        raise QualityCheckError(
            "PROBE_FAILED: " + (completed.stderr or "")[-500:]
        )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise QualityCheckError("PROBE_INVALID_JSON") from exc
    streams = payload.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = payload.get("format") or {}
    fps = 0.0
    if video is not None:
        numerator, _, denominator = str(video.get("avg_frame_rate") or "0/1").partition(
            "/"
        )
        try:
            fps = float(numerator) / float(denominator or 1)
        except (ValueError, ZeroDivisionError):
            fps = 0.0
    return {
        "duration_ms": int(float(fmt.get("duration") or 0) * 1000),
        "size_bytes": int(fmt.get("size") or path.stat().st_size),
        "format": fmt.get("format_name"),
        "video_codec": video.get("codec_name") if video else None,
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "fps": round(fps, 3),
        "audio_codec": audio.get("codec_name") if audio else None,
        "audio_sample_rate": int(audio.get("sample_rate") or 0) if audio else 0,
        "has_audio": audio is not None,
    }


def measure_loudness(path: Path, timeout_seconds: float = 180.0) -> dict[str, float] | None:
    """Measure integrated loudness, LRA and true peak with FFmpeg's EBU R128."""
    ffmpeg = resolve_tool("ffmpeg")
    if ffmpeg is None or not path.is_file():
        return None
    command = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-i",
        str(path),
        "-map",
        "0:a:0",
        "-af",
        "ebur128=peak=true",
        "-f",
        "null",
        "-",
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    text = completed.stderr or ""
    integrated = _LOUDNESS_RE.findall(text)
    lra = _LRA_RE.findall(text)
    peaks = _PEAK_RE.findall(text)
    if not integrated or not peaks:
        return None
    return {
        "integrated_lufs": float(integrated[-1]),
        "lra": float(lra[-1]) if lra else 0.0,
        "true_peak_db": float(peaks[-1]),
    }


def quality_report(
    path: Path,
    *,
    expected_duration_ms: int,
    expected_width: int,
    expected_height: int,
    expected_audio_sample_rate: int | None = None,
    loudness_target: dict[str, float] | None = None,
    expected_silence: bool = False,
    timeout_seconds: float = 60.0,
) -> dict[str, Any]:
    media = probe_media(path, timeout_seconds=timeout_seconds)
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, warn_only: bool = False) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail, "warn_only": warn_only})

    tolerance = max(1800, int(expected_duration_ms * 0.03))
    deviation = abs(media["duration_ms"] - expected_duration_ms)
    add("file_exists", True, str(path))
    add("duration", deviation <= tolerance, f"{media['duration_ms']} vs {expected_duration_ms}")
    add("video_stream", media["video_codec"] == "h264", str(media["video_codec"]))
    add(
        "resolution",
        media["width"] == expected_width and media["height"] == expected_height,
        f"{media['width']}x{media['height']}",
    )
    add("audio_stream", media["has_audio"], str(media["audio_codec"]))
    if expected_audio_sample_rate is not None:
        add(
            "audio_sample_rate",
            media["audio_sample_rate"] == expected_audio_sample_rate,
            f"{media['audio_sample_rate']} vs {expected_audio_sample_rate}",
        )
        add(
            "audio_codec",
            media["audio_codec"] == "aac",
            str(media["audio_codec"]),
        )
    add("size", media["size_bytes"] > 20_000, str(media["size_bytes"]))
    add("fps", media["fps"] >= 24, str(media["fps"]), warn_only=True)

    loudness: dict[str, float] | None = None
    if loudness_target is not None and not expected_silence:
        loudness = measure_loudness(path)
        target_integrated = float(loudness_target.get("integrated_lufs", -14.0))
        target_peak = float(loudness_target.get("true_peak_db", -1.0))
        if loudness is None:
            add("integrated_loudness", False, "无法测量响度", warn_only=True)
            add("true_peak", False, "无法测量真峰值", warn_only=True)
        else:
            add(
                "integrated_loudness",
                abs(loudness["integrated_lufs"] - target_integrated) <= 2.5,
                f"{loudness['integrated_lufs']} LUFS vs {target_integrated}",
            )
            add(
                "true_peak",
                loudness["true_peak_db"] <= target_peak + 0.5,
                f"{loudness['true_peak_db']} dBTP vs {target_peak}",
            )
            add(
                "loudness_range",
                True,
                f"{loudness['lra']} LU（仅作参考，不强制压缩）",
                warn_only=True,
            )

    failed = [c for c in checks if not c["ok"] and not c["warn_only"]]
    warned = [c for c in checks if not c["ok"] and c["warn_only"]]
    status = "FAIL" if failed else ("WARN" if warned else "PASS")
    return {
        "status": status,
        "checks": checks,
        "media": media,
        "loudness": loudness,
        "expected_duration_ms": expected_duration_ms,
        "expected_width": expected_width,
        "expected_height": expected_height,
        "expected_silence": expected_silence,
    }
