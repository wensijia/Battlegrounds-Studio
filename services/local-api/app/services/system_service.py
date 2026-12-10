from __future__ import annotations

import os
from pathlib import Path

from app.core.config import Settings
from app.core.paths import StorageLayout

DIRECTORY_LABELS = {
    "data_root": "Data root",
    "logs": "Application logs",
    "recordings": "Raw recordings",
    "videos": "Rendered videos",
    "covers": "Covers",
    "thumbnails": "Thumbnails",
    "profiles": "Profile workspaces",
    "backups": "Backups",
    "secrets": "Secret store",
    "run": "Runtime files",
}


def _scan(directory: Path, max_files: int = 50_000) -> tuple[int, int]:
    count = 0
    total = 0
    if not directory.exists():
        return 0, 0
    for root, _dirs, files in os.walk(directory):
        for name in files:
            try:
                stat = os.stat(os.path.join(root, name))
            except OSError:
                continue
            count += 1
            total += stat.st_size
            if count >= max_files:
                return count, total
    return count, total


class SystemService:
    def __init__(self, settings: Settings, layout: StorageLayout) -> None:
        self._settings = settings
        self._layout = layout

    def directories(self) -> list[dict[str, object]]:
        paths = {
            "data_root": self._settings.data_root,
            "logs": self._layout.logs_dir,
            "recordings": self._layout.recordings_dir,
            "videos": self._layout.videos_dir,
            "covers": self._layout.covers_dir,
            "thumbnails": self._layout.thumbnails_dir,
            "profiles": self._layout.profiles_dir,
            "backups": self._layout.backups_dir,
            "secrets": self._layout.secrets_dir,
            "run": self._layout.run_dir,
        }
        result: list[dict[str, object]] = []
        for key, path in paths.items():
            exists = path.exists()
            writable = exists and os.access(path, os.W_OK)
            file_count, size = _scan(path) if exists else (0, 0)
            result.append(
                {
                    "key": key,
                    "label": DIRECTORY_LABELS.get(key, key),
                    "path": str(path),
                    "exists": exists,
                    "writable": writable,
                    "file_count": file_count,
                    "size_bytes": size,
                }
            )
        return result
