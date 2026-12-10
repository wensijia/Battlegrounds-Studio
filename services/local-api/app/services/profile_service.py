from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ConflictError, NotFoundError
from app.core.paths import StorageLayout
from app.models.base import utcnow
from app.models.profile import Device, UserProfile

MAX_PROFILES = 8


class ProfileService:
    def __init__(self, session_factory: sessionmaker[Session], layout: StorageLayout) -> None:
        self._session_factory = session_factory
        self._layout = layout

    def _session(self) -> Session:
        return self._session_factory()

    def list_profiles(self, include_deleted: bool = False) -> list[UserProfile]:
        with self._session() as session:
            stmt = select(UserProfile).order_by(UserProfile.created_at.asc())
            if not include_deleted:
                stmt = stmt.where(UserProfile.deleted_at.is_(None))
            return list(session.scalars(stmt).all())

    def get(self, profile_id: str, include_deleted: bool = False) -> UserProfile:
        with self._session() as session:
            profile = session.get(UserProfile, profile_id)
            if profile is None or (profile.deleted_at is not None and not include_deleted):
                raise NotFoundError("Profile not found", details={"profile_id": profile_id})
            return profile

    def active_profile(self) -> UserProfile | None:
        with self._session() as session:
            return session.scalars(
                select(UserProfile)
                .where(
                    UserProfile.is_active.is_(True),
                    UserProfile.deleted_at.is_(None),
                )
                .limit(1)
            ).first()

    def create(
        self,
        display_name: str,
        avatar_path: str | None = None,
        settings: dict[str, object] | None = None,
    ) -> UserProfile:
        name = display_name.strip()
        with self._session() as session:
            existing = session.scalars(
                select(UserProfile).where(
                    UserProfile.deleted_at.is_(None),
                    func.lower(UserProfile.display_name) == name.lower(),
                )
            ).first()
            if existing is not None:
                raise ConflictError(
                    "A profile with this name already exists",
                    code="PROFILE_NAME_TAKEN",
                    details={"profile_id": existing.id},
                )
            total = session.scalar(
                select(func.count(UserProfile.id)).where(UserProfile.deleted_at.is_(None))
            )
            if total is not None and total >= MAX_PROFILES:
                raise ConflictError(
                    f"At most {MAX_PROFILES} profiles are supported",
                    code="PROFILE_LIMIT_REACHED",
                    details={"max_profiles": MAX_PROFILES},
                )
            make_active = total == 0
            profile = UserProfile(
                display_name=name,
                avatar_path=avatar_path,
                settings_json=dict(settings or {}),
                is_active=make_active,
            )
            session.add(profile)
            session.flush()
            self._layout.ensure_profile(profile.id)
            session.commit()
            session.refresh(profile)
            return profile

    def update(
        self,
        profile_id: str,
        display_name: str | None = None,
        avatar_path: str | None = None,
        settings: dict[str, object] | None = None,
    ) -> UserProfile:
        with self._session() as session:
            profile = session.get(UserProfile, profile_id)
            if profile is None or profile.deleted_at is not None:
                raise NotFoundError("Profile not found", details={"profile_id": profile_id})
            if display_name is not None:
                name = display_name.strip()
                duplicate = session.scalars(
                    select(UserProfile).where(
                        UserProfile.deleted_at.is_(None),
                        UserProfile.id != profile_id,
                        func.lower(UserProfile.display_name) == name.lower(),
                    )
                ).first()
                if duplicate is not None:
                    raise ConflictError(
                        "A profile with this name already exists",
                        code="PROFILE_NAME_TAKEN",
                        details={"profile_id": duplicate.id},
                    )
                profile.display_name = name
            if avatar_path is not None:
                profile.avatar_path = avatar_path
            if settings is not None:
                profile.settings_json = dict(settings)
            session.commit()
            session.refresh(profile)
            return profile

    def activate(self, profile_id: str) -> UserProfile:
        with self._session() as session:
            profile = session.get(UserProfile, profile_id)
            if profile is None or profile.deleted_at is not None:
                raise NotFoundError("Profile not found", details={"profile_id": profile_id})
            others = session.scalars(
                select(UserProfile).where(
                    UserProfile.is_active.is_(True), UserProfile.id != profile_id
                )
            ).all()
            for other in others:
                other.is_active = False
            profile.is_active = True
            session.commit()
            session.refresh(profile)
            return profile

    def delete(self, profile_id: str) -> None:
        with self._session() as session:
            profile = session.get(UserProfile, profile_id)
            if profile is None or profile.deleted_at is not None:
                raise NotFoundError("Profile not found", details={"profile_id": profile_id})
            was_active = profile.is_active
            profile.deleted_at = utcnow()
            profile.is_active = False
            if was_active:
                replacement = session.scalars(
                    select(UserProfile)
                    .where(
                        UserProfile.deleted_at.is_(None),
                        UserProfile.id != profile_id,
                    )
                    .order_by(UserProfile.created_at.asc())
                    .limit(1)
                ).first()
                if replacement is not None:
                    replacement.is_active = True
            session.commit()

    def ensure_default(self) -> UserProfile:
        profile = self.active_profile()
        if profile is not None:
            return profile
        existing = self.list_profiles()
        if existing:
            return self.activate(existing[0].id)
        return self.create("Player 1")

    def ensure_device(self, profile_id: str, device_name: str) -> Device:
        with self._session() as session:
            device = session.scalars(
                select(Device).where(Device.profile_id == profile_id)
            ).first()
            if device is None:
                device = Device(
                    profile_id=profile_id,
                    device_name=device_name,
                    status="ONLINE",
                    last_seen_at=utcnow(),
                )
                session.add(device)
            else:
                device.device_name = device_name
                device.last_seen_at = utcnow()
                device.status = "ONLINE"
            session.commit()
            session.refresh(device)
            return device
