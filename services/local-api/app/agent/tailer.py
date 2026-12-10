from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class TailResult:
    lines: list[str] = field(default_factory=list)
    offset: int = 0
    file_size: int = 0
    rotated: bool = False
    error: str | None = None


class PowerLogTailer:
    def __init__(
        self,
        path: Path,
        offset: int = 0,
        max_bytes_per_poll: int = 8 * 1024 * 1024,
    ) -> None:
        self.path = path
        self.offset = max(0, offset)
        self.max_bytes_per_poll = max_bytes_per_poll
        self._pending = b""

    def poll(self) -> TailResult:
        try:
            stat = self.path.stat()
        except OSError as exc:
            self._pending = b""
            return TailResult(offset=self.offset, error=f"log file unavailable: {exc.strerror}")
        size = stat.st_size
        rotated = False
        if size < self.offset:
            self.offset = 0
            self._pending = b""
            rotated = True
        if size == self.offset:
            return TailResult(offset=self.offset, file_size=size)
        try:
            with self.path.open("rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read(self.max_bytes_per_poll)
        except OSError as exc:
            return TailResult(
                offset=self.offset,
                file_size=size,
                error=f"log read failed: {exc.strerror}",
            )
        self.offset += len(chunk)
        buffer = self._pending + chunk
        parts = buffer.split(b"\n")
        self._pending = parts.pop() if parts else b""
        lines = [
            part.decode("utf-8", errors="replace").rstrip("\r")
            for part in parts
            if part.strip()
        ]
        return TailResult(
            lines=lines,
            offset=self.offset,
            file_size=size,
            rotated=rotated,
        )
