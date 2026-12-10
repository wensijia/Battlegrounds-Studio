from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import ContainerDep
from app.models.base import utcnow
from app.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness and readiness")
def health(container: ContainerDep) -> HealthResponse:
    database = "ok"
    try:
        with container.session_factory() as session:
            session.execute(text("SELECT 1"))
    except Exception:
        database = "error"
    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        version=container.settings.version,
        time=utcnow(),
        database=database,
        data_root=str(container.settings.data_root),
        agent_running=container.agent.status().running,
        obs_mode=container.settings.obs.mode,
    )
