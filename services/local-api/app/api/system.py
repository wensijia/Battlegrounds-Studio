from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.deps import ContainerDep
from app.schemas.config import DirectoriesOut
from app.schemas.files import BrowseEntryOut, BrowseOut, DriveOut, DrivesOut
from app.services.file_browser import browse_directory, list_drives
from app.video.style import AUDIO_SUFFIXES

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/directories", response_model=DirectoriesOut)
def list_directories(container: ContainerDep) -> DirectoriesOut:
    return DirectoriesOut(
        data_root=str(container.settings.data_root),
        directories=container.system.directories(),
    )


def _parse_extensions(raw: str | None) -> frozenset[str]:
    if not raw:
        return AUDIO_SUFFIXES
    items = {item.strip().lower() for item in raw.split(",") if item.strip()}
    normalized = {item if item.startswith(".") else f".{item}" for item in items}
    return frozenset(normalized) or AUDIO_SUFFIXES


@router.get("/browse", response_model=BrowseOut)
def browse_files(
    path: str | None = Query(default=None, max_length=4096),
    extensions: str | None = Query(default=None, max_length=200),
) -> BrowseOut:
    """Read-only directory listing used by the local file picker."""

    listing = browse_directory(path, _parse_extensions(extensions))
    return BrowseOut(
        path=listing.path,
        parent=listing.parent,
        directories=[
            BrowseEntryOut(name=item.name, path=item.path)
            for item in listing.directories
        ],
        files=[
            BrowseEntryOut(name=item.name, path=item.path, size=item.size)
            for item in listing.files
        ],
    )


@router.get("/drives", response_model=DrivesOut)
def get_drives() -> DrivesOut:
    """List local drives (Windows drive letters) for the file picker."""

    return DrivesOut(
        drives=[
            DriveOut(name=item.name, path=item.path, label=item.label, kind=item.kind)
            for item in list_drives()
        ]
    )
