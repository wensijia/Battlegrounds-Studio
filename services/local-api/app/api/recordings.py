from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import APIRouter, Query, Response
from fastapi.responses import FileResponse

from app.api.deps import ActiveProfileDep, ContainerDep
from app.core.errors import NotFoundError
from app.schemas.common import RecordingOut

router = APIRouter(prefix="/recordings", tags=["recordings"])


@router.get("", response_model=list[RecordingOut])
def list_recordings(
    container: ContainerDep,
    profile: ActiveProfileDep,
    response: Response,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[RecordingOut]:
    rows, total = container.sessions.list_recordings(profile.id, limit=limit, offset=offset)
    response.headers["X-Total-Count"] = str(total)
    return [RecordingOut.model_validate(row) for row in rows]


@router.get("/{recording_id}", response_model=RecordingOut)
def get_recording(
    recording_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> RecordingOut:
    row = container.sessions.get_recording(profile.id, recording_id)
    return RecordingOut.model_validate(row)


@router.get("/{recording_id}/file", response_class=FileResponse)
def get_recording_file(
    recording_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> FileResponse:
    row = container.sessions.get_recording(profile.id, recording_id)
    raw = row.output_path or row.source_path
    if not raw:
        raise NotFoundError("Recording file is not available")
    path = Path(raw)
    if not path.is_file():
        raise NotFoundError(
            "Recording file is missing", details={"path": str(path)}
        )
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=path.name)
