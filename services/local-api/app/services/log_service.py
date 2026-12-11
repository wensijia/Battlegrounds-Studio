from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import Settings

_MAX_TAIL_BYTES = 2 * 1024 * 1024

_CONSOLE_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}T\S+)\s+"
    r"\[(?P<level>[a-zA-Z]+)\s*\]\s+"
    r"(?P<event>.*?)\s+"
    r"\[(?P<logger>[^\]]+)\](?:\s+(?P<rest>.*))?$"
)
_LEVEL_ORDER = {"debug": 10, "info": 20, "warning": 30, "error": 40, "critical": 50}
_LEVEL_FILTERS = {"INFO": 20, "WARNING": 30, "ERROR": 40}


class LogService:
    """Reads the structured application log for the diagnostics page."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def tail(
        self, limit: int = 300, level: str | None = None, query: str | None = None
    ) -> tuple[list[dict[str, Any]], int, bool]:
        path = self._settings.logs_dir / "app.log"
        minimum = _LEVEL_FILTERS.get((level or "").upper(), 0)
        text = _read_tail(path)
        if not text:
            return [], 0, False

        raw_lines = text.splitlines()
        truncated = len(text) >= _MAX_TAIL_BYTES
        entries: list[dict[str, Any]] = []
        for raw in raw_lines:
            entry = _parse_line(raw)
            if entry is None:
                continue
            # Windows Proactor logs benign connection resets on shutdown as
            # asyncio callbacks; they are not actionable checkpoints.
            if entry["logger"] == "asyncio" and "ConnectionResetError" in entry["raw"]:
                continue
            if minimum and _LEVEL_ORDER.get(str(entry["level"]).lower(), 0) < minimum:
                continue
            if query:
                needle = query.casefold()
                haystack = " ".join(
                    str(entry.get(key) or "") for key in ("event", "detail", "logger", "raw")
                ).casefold()
                if needle not in haystack:
                    continue
            entries.append(entry)

        total = len(entries)
        return entries[-limit:][::-1], total, truncated


def _read_tail(path: Path) -> str:
    start = 0
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            start = max(0, size - _MAX_TAIL_BYTES)
            handle.seek(start)
            data = handle.read()
    except FileNotFoundError:
        return ""
    except OSError:
        return ""

    text = data.decode("utf-8", errors="replace")
    if start > 0:
        first_newline = text.find("\n")
        text = text[first_newline + 1 :] if first_newline >= 0 else ""
    return text


def _parse_line(raw: str) -> dict[str, Any] | None:
    raw = raw.strip()
    if not raw:
        return None

    if raw.startswith("{"):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            event = str(payload.get("event") or payload.get("message") or "")
            detail_fields = {
                key: value
                for key, value in payload.items()
                if key not in {"timestamp", "level", "logger", "event", "message"}
            }
            return {
                "time": _as_iso(payload.get("timestamp")),
                "level": str(payload.get("level") or "info").lower(),
                "event": _shorten(event, 160),
                "logger": str(payload.get("logger") or ""),
                "detail": _shorten(_format_detail(detail_fields), 600),
                "raw": raw,
            }

    match = _CONSOLE_RE.match(raw)
    if match:
        return {
            "time": match.group("ts"),
            "level": match.group("level").lower(),
            "event": _shorten(match.group("event").strip(), 160),
            "logger": match.group("logger").strip(),
            "detail": _shorten((match.group("rest") or "").strip(), 600),
            "raw": raw,
        }

    return {
        "time": None,
        "level": "info",
        "event": _shorten(raw, 400),
        "logger": "",
        "detail": "",
        "raw": raw,
    }


def _as_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, tz=UTC).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    return str(value)


def _shorten(value: str, limit: int) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


def _format_detail(fields: dict[str, Any]) -> str:
    parts = []
    for key, value in fields.items():
        if value is None or value == "":
            continue
        if isinstance(value, (dict, list)):
            rendered = json.dumps(value, ensure_ascii=False)
        else:
            rendered = str(value)
        parts.append(f"{key}={_shorten(rendered, 300)}")
    return " ".join(parts)
