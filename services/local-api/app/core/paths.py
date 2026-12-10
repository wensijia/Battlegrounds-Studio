from __future__ import annotations

import re
import shutil
from pathlib import Path

from app.core.errors import PathViolation

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_REQUIRED_DIRS = (
    "logs",
    "recordings",
    "videos",
    "covers",
    "thumbnails",
    "profiles",
    "backups",
    "secrets",
    "run",
)


class StorageLayout:
    """Owns the data root and enforces that managed paths stay inside it."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).expanduser().resolve()

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for name in _REQUIRED_DIRS:
            (self.root / name).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------- paths
    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def recordings_dir(self) -> Path:
        return self.root / "recordings"

    @property
    def videos_dir(self) -> Path:
        return self.root / "videos"

    @property
    def covers_dir(self) -> Path:
        return self.root / "covers"

    @property
    def thumbnails_dir(self) -> Path:
        return self.root / "thumbnails"

    @property
    def profiles_dir(self) -> Path:
        return self.root / "profiles"

    @property
    def backups_dir(self) -> Path:
        return self.root / "backups"

    @property
    def secrets_dir(self) -> Path:
        return self.root / "secrets"

    @property
    def run_dir(self) -> Path:
        return self.root / "run"

    # ------------------------------------------------------------------ profile
    def profile_root(self, profile_id: str) -> Path:
        if not _SAFE_ID.match(profile_id):
            raise PathViolation("Unsafe profile identifier")
        return self.root / "profiles" / profile_id

    def ensure_profile(self, profile_id: str) -> dict[str, Path]:
        base = self.profile_root(profile_id)
        dirs = {
            "root": base,
            "recordings": base / "recordings",
            "videos": base / "videos",
            "covers": base / "covers",
            "thumbnails": base / "thumbnails",
        }
        for path in dirs.values():
            path.mkdir(parents=True, exist_ok=True)
        return dirs

    # ------------------------------------------------------------------- safety
    def resolve_inside(self, path: str | Path) -> Path:
        resolved = Path(path).expanduser().resolve()
        if resolved != self.root and not resolved.is_relative_to(self.root):
            raise PathViolation()
        return resolved

    def is_inside(self, path: Path) -> bool:
        try:
            resolved = Path(path).expanduser().resolve()
        except OSError:
            return False
        return resolved == self.root or resolved.is_relative_to(self.root)

    # ------------------------------------------------------------------ storage
    def disk_status(self) -> dict[str, object]:
        usage = shutil.disk_usage(self.root)
        return {
            "data_root": str(self.root),
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
        }


def validate_external_directory(raw: str) -> Path:
    """Validate a user-supplied directory that may live outside the data root."""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise PathViolation("Directory path must be absolute")
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise PathViolation(f"Directory does not exist: {path}") from exc
    if not resolved.is_dir():
        raise PathViolation(f"Not a directory: {resolved}")
    return resolved
