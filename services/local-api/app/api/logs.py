from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.deps import ContainerDep
from app.schemas.logs import LogEntryOut, LogsOut

router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("", response_model=LogsOut)
def list_logs(
    container: ContainerDep,
    limit: int = Query(default=300, ge=1, le=2000),
    level: str | None = Query(default=None, pattern="^(INFO|WARNING|ERROR)$"),
    q: str | None = Query(default=None, max_length=200),
) -> LogsOut:
    entries, total, truncated = container.logs.tail(limit=limit, level=level, query=q)
    return LogsOut(
        path=str(container.settings.logs_dir / "app.log"),
        entries=[LogEntryOut.model_validate(entry) for entry in entries],
        total=total,
        truncated=truncated,
    )
