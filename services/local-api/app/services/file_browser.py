from __future__ import annotations

import ctypes
import os
import string
from dataclasses import dataclass, field
from pathlib import Path

from app.core.errors import PathViolation

#: Upper bound per kind so a huge folder cannot stall the UI.
MAX_ENTRIES = 500


@dataclass(frozen=True, slots=True)
class BrowseEntry:
    name: str
    path: str
    size: int | None = None


@dataclass(frozen=True, slots=True)
class BrowseListing:
    path: str
    parent: str | None
    directories: list[BrowseEntry] = field(default_factory=list)
    files: list[BrowseEntry] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class DriveEntry:
    name: str
    path: str
    label: str = ""
    kind: str = "unknown"


#: Drive type codes returned by Win32 ``GetDriveTypeW``.
_DRIVE_KINDS = {
    0: "unknown",
    1: "unknown",
    2: "removable",
    3: "fixed",
    4: "network",
    5: "cdrom",
    6: "ramdisk",
}


def _drive_roots() -> list[str]:
    """Return mounted Windows drive roots such as ``C:\\``."""

    if os.name != "nt":
        return []
    lister = getattr(os, "listdrives", None)
    if lister is not None:
        try:
            return [str(root) for root in lister()]
        except OSError:
            pass
    return [f"{letter}:\\" for letter in string.ascii_uppercase if os.path.exists(f"{letter}:\\")]


def _drive_metadata(root: str) -> tuple[str, str]:
    """Return ``(kind, volume_label)`` for one drive root, best-effort."""

    if os.name != "nt":
        return "unknown", ""
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_drive_type = kernel32.GetDriveTypeW
        get_drive_type.argtypes = [ctypes.c_wchar_p]
        get_drive_type.restype = ctypes.c_uint
        kind = _DRIVE_KINDS.get(int(get_drive_type(root)), "unknown")

        label = ctypes.create_unicode_buffer(261)
        get_volume_information = kernel32.GetVolumeInformationW
        get_volume_information.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint,
        ]
        get_volume_information.restype = ctypes.c_int
        ok = get_volume_information(root, label, len(label), None, None, None, None, 0)
        return kind, label.value if ok else ""
    except (OSError, ValueError):
        return "unknown", ""


def list_drives() -> list[DriveEntry]:
    """Enumerate local drives for the file picker (Windows drive letters)."""

    drives: list[DriveEntry] = []
    for root in _drive_roots():
        kind, label = _drive_metadata(root)
        name = root.rstrip("\\/") or root
        drives.append(DriveEntry(name=name, path=root, label=label, kind=kind))
    drives.sort(key=lambda item: item.name.casefold())
    return drives


def browse_directory(raw: str | None, extensions: frozenset[str]) -> BrowseListing:
    """List one directory for the local file picker (read-only metadata).

    Directories are always listed; files are filtered by ``extensions``. When
    ``raw`` points at a file the parent folder is listed, so re-opening an
    existing selection lands in the right place.
    """

    base = Path(raw).expanduser() if raw else Path.home()
    if not base.is_absolute():
        raise PathViolation("Directory path must be absolute")
    try:
        resolved = base.resolve(strict=True)
    except OSError as exc:
        raise PathViolation(f"Directory does not exist: {base}") from exc
    if resolved.is_file():
        resolved = resolved.parent
    if not resolved.is_dir():
        raise PathViolation(f"Not a directory: {resolved}")

    directories: list[BrowseEntry] = []
    files: list[BrowseEntry] = []
    try:
        entries = list(resolved.iterdir())
    except OSError as exc:
        raise PathViolation(f"Cannot read directory: {resolved}") from exc
    for entry in entries:
        try:
            is_dir = entry.is_dir()
        except OSError:
            continue
        if is_dir:
            if len(directories) < MAX_ENTRIES:
                directories.append(BrowseEntry(entry.name, str(entry)))
            continue
        if entry.suffix.lower() not in extensions or len(files) >= MAX_ENTRIES:
            continue
        try:
            size = entry.stat().st_size
        except OSError:
            size = None
        files.append(BrowseEntry(entry.name, str(entry), size))

    directories.sort(key=lambda item: item.name.casefold())
    files.sort(key=lambda item: item.name.casefold())
    parent = str(resolved.parent) if resolved.parent != resolved else None
    return BrowseListing(str(resolved), parent, directories, files)
