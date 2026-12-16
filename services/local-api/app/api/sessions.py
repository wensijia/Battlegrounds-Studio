from __future__ import annotations

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from app.api.deps import ActiveProfileDep, ContainerDep
from app.models.game import GameEvent
from app.schemas.common import (
    BatchDeleteSessionsRequest,
    BatchDeleteSessionsResult,
    DeleteSessionResult,
    GameEventOut,
    RecordingOut,
    SessionDetail,
    SessionSummary,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.get("", response_model=list[SessionSummary])
def list_sessions(
    container: ContainerDep,
    profile: ActiveProfileDep,
    response: Response,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    recording_status: str | None = Query(default=None),
) -> list[SessionSummary]:
    rows, total = container.sessions.list_sessions(
        profile.id, limit=limit, offset=offset, recording_status=recording_status
    )
    response.headers["X-Total-Count"] = str(total)
    return [SessionSummary.model_validate(row) for row in rows]


@router.post("/batch-delete", response_model=BatchDeleteSessionsResult)
def batch_delete_sessions(
    payload: BatchDeleteSessionsRequest,
    container: ContainerDep,
    profile: ActiveProfileDep,
) -> BatchDeleteSessionsResult:
    deleted_ids, missing_ids, files_deleted, file_errors = container.sessions.delete_sessions(
        profile.id, payload.session_ids, delete_files=payload.delete_files
    )
    return BatchDeleteSessionsResult(
        message="Game sessions deleted",
        requested=len(payload.session_ids),
        deleted=len(deleted_ids),
        deleted_ids=deleted_ids,
        missing_ids=missing_ids,
        files_deleted=files_deleted,
        file_errors=file_errors,
    )


@router.delete("/{session_id}", response_model=DeleteSessionResult)
def delete_session(
    session_id: str,
    container: ContainerDep,
    profile: ActiveProfileDep,
    delete_files: bool = Query(default=False),
) -> DeleteSessionResult:
    files_deleted, file_errors = container.sessions.delete_session(
        profile.id, session_id, delete_files=delete_files
    )
    return DeleteSessionResult(
        message="Game session deleted",
        files_deleted=files_deleted,
        file_errors=file_errors,
    )


@router.get("/{session_id}", response_model=SessionDetail)
def get_session(
    session_id: str, container: ContainerDep, profile: ActiveProfileDep
) -> SessionDetail:
    session = container.sessions.get_session(profile.id, session_id)
    recording = container.sessions.recording_for(session_id)
    return SessionDetail(
        **SessionSummary.model_validate(session).model_dump(),
        recording=RecordingOut.model_validate(recording) if recording else None,
        event_counts=container.sessions.event_counts(session_id),
        highlights=container.sessions.highlight_count(session_id),
    )


@router.get("/{session_id}/events", response_model=list[GameEventOut])
def list_events(
    session_id: str,
    container: ContainerDep,
    profile: ActiveProfileDep,
    limit: int = Query(default=500, ge=1, le=5000),
) -> list[GameEventOut]:
    container.sessions.get_session(profile.id, session_id)
    with container.session_factory() as db:
        rows = db.scalars(
            select(GameEvent)
            .where(GameEvent.session_id == session_id)
            .order_by(GameEvent.event_time.asc())
            .limit(limit)
        ).all()
    return [GameEventOut.model_validate(row) for row in rows]
