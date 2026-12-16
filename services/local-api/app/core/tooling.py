from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from app.core.logging import get_logger

logger = get_logger(__name__)

#: Environment variables that pin an external tool to an explicit executable.
OVERRIDE_ENV = {
    "ffmpeg": "BGS_FFMPEG_PATH",
    "ffprobe": "BGS_FFPROBE_PATH",
}

_resolved: dict[str, str] = {}
_miss_until: dict[str, float] = {}

#: Negative lookups are cached briefly so status polling stays cheap.
TOOL_MISS_TTL_SECONDS = 10.0


def _fallback_candidates(name: str) -> list[Path]:
    """Well-known Windows install locations used when PATH is stale.

    A long-lived terminal keeps the PATH it was started with. When FFmpeg was
    installed later (WinGet, Chocolatey, Scoop) that shell cannot resolve
    ``ffprobe`` even though the binary exists, which used to make every
    recording look unplayable.
    """

    executable = f"{name}.exe" if os.name == "nt" else name
    candidates: list[Path] = []
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        root = Path(local_appdata)
        candidates.append(root / "Microsoft" / "WinGet" / "Links" / executable)
        packages = root / "Microsoft" / "WinGet" / "Packages"
        if packages.is_dir():
            for package in sorted(packages.glob("Gyan.FFmpeg*")):
                candidates.extend(sorted(package.glob(f"**/bin/{executable}")))
    userprofile = os.environ.get("USERPROFILE")
    if userprofile:
        candidates.append(Path(userprofile) / "scoop" / "shims" / executable)
    program_data = os.environ.get("PROGRAMDATA")
    if program_data:
        candidates.append(Path(program_data) / "chocolatey" / "bin" / executable)
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")):
        if base:
            candidates.append(Path(base) / "ffmpeg" / "bin" / executable)
    return candidates


def resolve_tool(name: str) -> str | None:
    """Return a usable executable for ``name`` or ``None`` when unavailable.

    Successful resolutions are cached because PATH cannot change inside a
    running process; failures are re-evaluated so a later install is picked up
    without restarting the API.
    """

    cached = _resolved.get(name)
    if cached is not None and Path(cached).is_file():
        return cached
    if time.monotonic() < _miss_until.get(name, 0.0):
        return None

    override_var = OVERRIDE_ENV.get(name)
    if override_var:
        override = os.environ.get(override_var)
        if override:
            candidate = Path(override)
            if candidate.is_file():
                _resolved[name] = str(candidate)
                return str(candidate)
            logger.warning(
                "tool_override_invalid", tool=name, variable=override_var, path=override
            )

    found = shutil.which(name)
    if found is not None:
        _resolved[name] = found
        return found

    if os.name == "nt":
        for candidate in _fallback_candidates(name):
            if candidate.is_file():
                logger.info("tool_resolved_from_fallback", tool=name, path=str(candidate))
                _resolved[name] = str(candidate)
                return str(candidate)
    _miss_until[name] = time.monotonic() + TOOL_MISS_TTL_SECONDS
    return None


def tooling_report() -> dict[str, str | None]:
    """Resolved paths used for startup diagnostics."""

    return {name: resolve_tool(name) for name in ("ffmpeg", "ffprobe")}


def reset_cache() -> None:
    _resolved.clear()
    _miss_until.clear()
