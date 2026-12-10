from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.container import AppContainer
from app.core.errors import NotFoundError
from app.models.profile import UserProfile


def get_container(request: Request) -> AppContainer:
    container = getattr(request.app.state, "container", None)
    if container is None:  # pragma: no cover - defensive
        raise RuntimeError("Application container is not initialised")
    return container


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def get_active_profile(container: ContainerDep) -> UserProfile:
    profile = container.profiles.active_profile()
    if profile is None:
        raise NotFoundError("No active profile", code="NO_ACTIVE_PROFILE")
    return profile


ActiveProfileDep = Annotated[UserProfile, Depends(get_active_profile)]
