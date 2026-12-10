from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import ContainerDep
from app.schemas.common import MessageResponse
from app.schemas.profile import ProfileCreate, ProfileList, ProfileOut, ProfileUpdate
from app.services.profile_service import MAX_PROFILES

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _list_payload(container: ContainerDep) -> ProfileList:
    items = container.profiles.list_profiles()
    active = container.profiles.active_profile()
    return ProfileList(
        items=[ProfileOut.model_validate(item) for item in items],
        active_profile_id=active.id if active else None,
        max_profiles=MAX_PROFILES,
    )


@router.get("", response_model=ProfileList)
def list_profiles(container: ContainerDep) -> ProfileList:
    return _list_payload(container)


@router.post("", response_model=ProfileOut, status_code=status.HTTP_201_CREATED)
def create_profile(payload: ProfileCreate, container: ContainerDep) -> ProfileOut:
    profile = container.profiles.create(
        display_name=payload.display_name,
        avatar_path=payload.avatar_path,
        settings=payload.settings,
    )
    return ProfileOut.model_validate(profile)


@router.get("/{profile_id}", response_model=ProfileOut)
def get_profile(profile_id: str, container: ContainerDep) -> ProfileOut:
    return ProfileOut.model_validate(container.profiles.get(profile_id))


@router.patch("/{profile_id}", response_model=ProfileOut)
def update_profile(
    profile_id: str, payload: ProfileUpdate, container: ContainerDep
) -> ProfileOut:
    changes = payload.model_dump(exclude_unset=True)
    profile = container.profiles.update(
        profile_id,
        display_name=changes.get("display_name"),
        avatar_path=changes.get("avatar_path"),
        settings=changes.get("settings"),
    )
    return ProfileOut.model_validate(profile)


@router.post("/{profile_id}/activate", response_model=ProfileOut)
def activate_profile(profile_id: str, container: ContainerDep) -> ProfileOut:
    profile = container.profiles.activate(profile_id)
    container.agent.rescan()
    container.events.publish("profile.activated", {"profile_id": profile.id})
    return ProfileOut.model_validate(profile)


@router.delete("/{profile_id}", response_model=MessageResponse)
def delete_profile(profile_id: str, container: ContainerDep) -> MessageResponse:
    container.profiles.delete(profile_id)
    container.events.publish("profile.deleted", {"profile_id": profile_id})
    return MessageResponse(message="Profile deleted. Its recordings were preserved.")
