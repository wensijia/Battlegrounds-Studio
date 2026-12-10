from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class LogDirCandidate:
    path: Path
    source: str
    confidence: float
    exists: bool
    writable: bool
    has_power_log: bool


def _candidate(path: Path, source: str, confidence: float) -> LogDirCandidate:
    try:
        exists = path.is_dir()
        writable = exists and os.access(path, os.W_OK)
        has_power_log = exists and (path / "Power.log").is_file()
    except OSError:
        exists = writable = has_power_log = False
    return LogDirCandidate(
        path=path,
        source=source,
        confidence=confidence,
        exists=exists,
        writable=writable,
        has_power_log=has_power_log,
    )


def _registry_values() -> list[tuple[str, str]]:
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:  # pragma: no cover - non-Windows
        return []
    lookups = [
        (winreg.HKEY_CURRENT_USER, r"Software\Blizzard Entertainment\Hearthstone"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Blizzard Entertainment\Hearthstone"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Blizzard Entertainment\Hearthstone"),
    ]
    value_names = ("InstallLocation", "InstallPath", "Path", "Install Dir")
    found: list[tuple[str, str]] = []
    for hive, key_path in lookups:
        try:
            with winreg.OpenKey(hive, key_path) as key:
                for name in value_names:
                    try:
                        raw, _kind = winreg.QueryValueEx(key, name)
                    except OSError:
                        continue
                    if isinstance(raw, str) and raw.strip():
                        found.append((raw.strip(), f"registry:{key_path}"))
                        break
        except OSError:
            continue
    return found


def _steam_libraries() -> list[Path]:
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return []
    roots: list[Path] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
            if isinstance(steam_path, str) and steam_path:
                roots.append(Path(steam_path))
    except OSError:
        pass
    libraries: list[Path] = []
    for root in roots:
        libraries.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in re.finditer(r'"path"\s+"([^"]+)"', text):
            raw = match.group(1).replace("\\\\", "\\")
            try:
                libraries.append(Path(raw))
            except (OSError, ValueError):
                continue
    return libraries


def _process_log_dirs() -> list[tuple[Path, str, float]]:
    """Derive log directories from a running Hearthstone process.

    Battle.net installs are frequently outside the paths recorded in the
    Windows registry, so the live executable path is the most reliable hint.
    """
    if os.name != "nt":
        return []
    try:
        import psutil
    except ImportError:  # pragma: no cover - psutil is a hard dependency
        return []
    names = {"hearthstone.exe", "hearthstone"}
    found: list[tuple[Path, str, float]] = []
    for proc in psutil.process_iter(["name", "exe"]):
        try:
            name = (proc.info.get("name") or "").casefold()
            if name not in names:
                continue
            exe = proc.info.get("exe")
        except (psutil.Error, OSError):
            continue
        if not exe:
            continue
        install = Path(exe).parent
        found.append((install / "Logs", "running game process", 0.99))
        found.append((install / "Hearthstone" / "Logs", "running game process", 0.9))
    return found


def _drive_log_dirs() -> list[tuple[Path, str, float]]:
    """Check common per-drive install layouts without a recursive scan."""
    if os.name != "nt":
        return []
    try:
        import psutil
    except ImportError:  # pragma: no cover
        return []
    found: list[tuple[Path, str, float]] = []
    try:
        partitions = psutil.disk_partitions(all=False)
    except (psutil.Error, OSError):
        return []
    layouts = (
        Path("Battle.net") / "Hearthstone" / "Logs",
        Path("Hearthstone") / "Logs",
        Path("Games") / "Hearthstone" / "Logs",
        Path("Program Files") / "Hearthstone" / "Logs",
    )
    for partition in partitions:
        opts = (partition.opts or "").casefold()
        if "cdrom" in opts or "removable" in opts:
            continue
        root = Path(partition.mountpoint)
        for layout in layouts:
            found.append((root / layout, "drive scan", 0.55))
    return found


def _latest_session_dir(base: Path) -> Path | None:
    """Return the current ``Logs/<session>/`` folder for a timestamped layout.

    Current Hearthstone builds write each launch into its own timestamped
    subfolder instead of putting Power.log directly in the Logs directory.  The
    folder exists before ``Power.log`` does (the game creates it on launch and
    the log on game start), so the newest folder is returned even while the
    file is still absent.  That lets the agent watch the right path and attach
    immediately instead of waiting for the next discovery pass.
    """
    try:
        if not base.is_dir() or (base / "Power.log").is_file():
            return None
        children = [child for child in base.iterdir() if child.is_dir()]
        if not children:
            return None
        with_power: list[tuple[float, Path]] = []
        for child in children:
            try:
                mtime = (child / "Power.log").stat().st_mtime
            except OSError:
                continue
            with_power.append((mtime, child))
        if with_power:
            return max(with_power, key=lambda item: item[0])[1]
        timestamped = [child for child in children if child.name.startswith("Hearthstone_")]
        candidates = timestamped or children
        return max(candidates, key=lambda child: child.stat().st_mtime)
    except OSError:
        return None


def discover_log_dirs(
    manual_override: Path | None = None, env_dir: Path | None = None
) -> list[LogDirCandidate]:
    """Return candidate Hearthstone ``Logs`` directories, best first."""
    raw: list[tuple[Path, str, float]] = []
    if manual_override is not None:
        raw.append((manual_override, "manual override", 1.0))
    if env_dir is not None:
        raw.append((env_dir, "environment", 0.95))

    raw.extend(_process_log_dirs())

    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        raw.append(
            (
                Path(local_appdata) / "Blizzard" / "Hearthstone" / "Logs",
                "blizzard local appdata",
                0.9,
            )
        )
    program_data = os.environ.get("PROGRAMDATA")
    if program_data:
        raw.append(
            (
                Path(program_data) / "Blizzard Entertainment" / "Hearthstone" / "Logs",
                "blizzard programdata",
                0.6,
            )
        )

    for install, source in _registry_values():
        raw.append((Path(install) / "Logs", source, 0.8))
        raw.append((Path(install) / "Hearthstone" / "Logs", source, 0.7))

    for env_name in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
        root = os.environ.get(env_name)
        if root:
            raw.append((Path(root) / "Hearthstone" / "Logs", f"{env_name} default", 0.5))

    for library in _steam_libraries():
        raw.append(
            (
                library / "steamapps" / "common" / "Hearthstone" / "Logs",
                "steam library",
                0.65,
            )
        )

    raw.extend(_drive_log_dirs())

    expanded: list[tuple[Path, str, float]] = []
    for path, source, confidence in raw:
        session_dir = _latest_session_dir(path)
        if session_dir is not None:
            expanded.append(
                (session_dir, f"{source} (session folder)", min(confidence + 0.02, 1.0))
            )
    raw.extend(expanded)

    deduped: dict[str, LogDirCandidate] = {}
    for path, source, confidence in raw:
        try:
            key = str(path.resolve()).casefold()
        except OSError:
            key = str(path).casefold()
        existing = deduped.get(key)
        candidate = _candidate(path, source, confidence)
        if existing is None:
            deduped[key] = candidate
        elif candidate.confidence > existing.confidence:
            best = LogDirCandidate(
                path=candidate.path,
                source=candidate.source,
                confidence=candidate.confidence,
                exists=candidate.exists or existing.exists,
                writable=candidate.writable or existing.writable,
                has_power_log=candidate.has_power_log or existing.has_power_log,
            )
            deduped[key] = best
    candidates = sorted(
        deduped.values(),
        key=lambda item: (not item.has_power_log, not item.exists, -item.confidence),
    )
    logger.debug(
        "log_dir_discovery",
        candidates=[str(item.path) for item in candidates[:5]],
    )
    return candidates


def select_log_dir(
    manual_override: Path | None = None, env_dir: Path | None = None
) -> LogDirCandidate | None:
    candidates = discover_log_dirs(manual_override, env_dir)
    for candidate in candidates:
        if candidate.has_power_log:
            return candidate
    for candidate in candidates:
        if candidate.exists:
            return candidate
    return candidates[0] if candidates else None
