from __future__ import annotations

import subprocess

from app.core.tooling import resolve_tool
from app.video.style import OutputSpec


class EncoderSelector:
    """Chooses a working H.264 encoder without lying about GPU availability."""

    def __init__(self) -> None:
        self._availability: dict[str, bool] = {}

    def _ffmpeg(self) -> str:
        ffmpeg = resolve_tool("ffmpeg")
        if ffmpeg is None:
            raise RuntimeError("FFMPEG_NOT_FOUND")
        return ffmpeg

    def available(self, name: str, timeout_seconds: float = 30.0) -> bool:
        if name in self._availability:
            return self._availability[name]
        command = [
            self._ffmpeg(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=256x144:r=30:d=0.2",
            "-frames:v",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            name,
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
            result = completed.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            result = False
        self._availability[name] = result
        return result

    def resolve(self, spec: OutputSpec) -> str:
        if spec.encoder != "auto":
            return spec.encoder
        if self.available("h264_nvenc"):
            return "h264_nvenc"
        return spec.fallback_encoder
