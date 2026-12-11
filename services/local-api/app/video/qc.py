from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


class QualityCheckError(RuntimeError):
    pass


def probe_media(path: Path, timeout_seconds: float = 60.0) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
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
        "has_audio": audio is not None,
    }


def quality_report(
    path: Path,
    *,
    expected_duration_ms: int,
    expected_width: int,
    expected_height: int,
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
    add("size", media["size_bytes"] > 20_000, str(media["size_bytes"]))
    add("fps", media["fps"] >= 24, str(media["fps"]), warn_only=True)

    failed = [c for c in checks if not c["ok"] and not c["warn_only"]]
    warned = [c for c in checks if not c["ok"] and c["warn_only"]]
    status = "FAIL" if failed else ("WARN" if warned else "PASS")
    return {
        "status": status,
        "checks": checks,
        "media": media,
        "expected_duration_ms": expected_duration_ms,
        "expected_width": expected_width,
        "expected_height": expected_height,
    }
