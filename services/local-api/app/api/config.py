from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import ContainerDep
from app.schemas.config import ConfigOut, ConfigUpdate

router = APIRouter(prefix="/config", tags=["config"])


def _payload(container: ContainerDep) -> ConfigOut:
    return ConfigOut(
        values=container.config.values(),
        defaults=container.config.defaults(),
        environment=container.settings.env,
        data_root=str(container.settings.data_root),
        obs_mode=container.settings.obs.mode,
        agent_enabled=container.settings.agent.enabled,
    )


@router.get("", response_model=ConfigOut)
def get_config(container: ContainerDep) -> ConfigOut:
    return _payload(container)


@router.patch("", response_model=ConfigOut)
def update_config(payload: ConfigUpdate, container: ContainerDep) -> ConfigOut:
    patch = payload.patch()
    container.config.update(patch)
    if "capture_log_dir" in patch:
        container.agent.rescan()
    container.events.publish("config.updated", {"keys": sorted(patch)})
    return _payload(container)
