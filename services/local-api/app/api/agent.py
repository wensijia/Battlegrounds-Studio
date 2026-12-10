from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter

from app.api.deps import ContainerDep
from app.core.paths import validate_external_directory
from app.core.security import create_secret_store
from app.schemas.agent import (
    AgentCommandResult,
    AgentStatusOut,
    LogDirCandidate,
    LogDirDiscoveryOut,
    LogDirValidateRequest,
    LogDirValidationOut,
    ObsPasswordResult,
    ObsPasswordUpdate,
    ObsTestOut,
)

router = APIRouter(prefix="/agent", tags=["agent"])


@router.get("/status", response_model=AgentStatusOut)
def get_status(container: ContainerDep) -> AgentStatusOut:
    return container.agent.status()


@router.post("/start", response_model=AgentCommandResult)
async def start_agent(container: ContainerDep) -> AgentCommandResult:
    if not container.settings.agent.enabled:
        return AgentCommandResult(
            accepted=False, message="Capture agent is disabled by configuration"
        )
    await container.agent.start()
    return AgentCommandResult(accepted=True, message="Capture agent started")


@router.post("/stop", response_model=AgentCommandResult)
async def stop_agent(container: ContainerDep) -> AgentCommandResult:
    await container.agent.stop()
    return AgentCommandResult(accepted=True, message="Capture agent stopped")


@router.post("/rescan", response_model=AgentCommandResult)
def rescan(container: ContainerDep) -> AgentCommandResult:
    container.agent.rescan()
    return AgentCommandResult(
        accepted=True, message="Log directory discovery will run again"
    )


@router.get("/log-sources", response_model=LogDirDiscoveryOut)
def log_sources(container: ContainerDep) -> LogDirDiscoveryOut:
    values = container.config.values()
    candidates = container.agent.log_candidates()
    status = container.agent.status()
    selected = None
    if status.log_source.path:
        selected = str(Path(status.log_source.path).parent)
    return LogDirDiscoveryOut(
        candidates=[
            LogDirCandidate(
                path=str(item.path),
                exists=item.exists,
                writable=item.writable,
                source=item.source,
                confidence=item.confidence,
                has_power_log=item.has_power_log,
            )
            for item in candidates
        ],
        selected=selected,
        manual_override=values.capture_log_dir,
    )


@router.post("/log-sources/validate", response_model=LogDirValidationOut)
def validate_log_source(payload: LogDirValidateRequest) -> LogDirValidationOut:
    path = validate_external_directory(payload.path)
    power_log = path / "Power.log"
    if power_log.is_file():
        message = "Power.log found. This directory can be used immediately."
    else:
        message = (
            "Directory exists but Power.log is missing. Start Hearthstone with "
            "verbose logging enabled, then validate again."
        )
    return LogDirValidationOut(
        path=str(path),
        exists=True,
        has_power_log=power_log.is_file(),
        message=message,
    )


@router.put("/obs/password", response_model=ObsPasswordResult)
async def set_obs_password(
    payload: ObsPasswordUpdate, container: ContainerDep
) -> ObsPasswordResult:
    secret_name = container.settings.obs.password_secret
    store = create_secret_store(container.settings.secrets_dir)
    if payload.password:
        store.set(secret_name, payload.password)
        stored = True
    else:
        store.delete(secret_name)
        stored = False
    await container.recorder.reset_client()
    return ObsPasswordResult(stored=stored, secret_name=secret_name)


@router.post("/obs/test", response_model=ObsTestOut)
async def test_obs(container: ContainerDep) -> ObsTestOut:
    result = await container.recorder.test_connection()
    server_version = result.get("server_version")
    error = result.get("error")
    return ObsTestOut(
        connected=bool(result.get("connected")),
        server_version=server_version if isinstance(server_version, str) else None,
        error=error if isinstance(error, str) else None,
        mode=str(result.get("mode") or container.settings.obs.mode),
    )
