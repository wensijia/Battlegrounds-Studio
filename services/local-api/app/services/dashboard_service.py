from __future__ import annotations

import shutil
from datetime import UTC, datetime

from app.core.config import Settings
from app.core.paths import StorageLayout
from app.schemas.agent import AgentStatusOut
from app.schemas.common import DiskUsage, RecordingOut, SessionSummary
from app.schemas.dashboard import DashboardOut, DashboardStats, DashboardWarning
from app.schemas.profile import ProfileOut
from app.services.profile_service import ProfileService
from app.services.session_service import SessionService


class DashboardService:
    def __init__(
        self,
        settings: Settings,
        layout: StorageLayout,
        profiles: ProfileService,
        sessions: SessionService,
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._profiles = profiles
        self._sessions = sessions

    def build(self, agent_status: AgentStatusOut) -> DashboardOut:
        profile = self._profiles.active_profile()
        profiles_total = len(self._profiles.list_profiles())
        disk = self._disk()
        if profile is None:
            return DashboardOut(
                profile=None,
                profiles_total=profiles_total,
                stats=DashboardStats(),
                agent=agent_status,
                disk=disk,
                warnings=[
                    DashboardWarning(
                        code="NO_PROFILE",
                        message="No profile selected. Create a profile to start recording.",
                    )
                ],
            )
        start_of_today = datetime.now(UTC).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        stats = self._sessions.stats(profile.id, start_of_today)
        recent, _total = self._sessions.list_sessions(profile.id, limit=5)
        recordings, _ = self._sessions.list_recordings(profile.id, limit=5)
        warnings: list[DashboardWarning] = []
        if not agent_status.enabled:
            warnings.append(
                DashboardWarning(
                    code="AGENT_DISABLED",
                    message="Capture agent is disabled by configuration.",
                )
            )
        elif not agent_status.running:
            warnings.append(
                DashboardWarning(
                    code="AGENT_NOT_RUNNING",
                    message="Capture agent is not running.",
                )
            )
        if not agent_status.obs.connected and agent_status.obs.mode != "mock":
            warnings.append(
                DashboardWarning(
                    code="OBS_DISCONNECTED",
                    message="OBS is not connected. Games will be detected but not recorded.",
                )
            )
        if not agent_status.log_source.exists and agent_status.enabled:
            warnings.append(
                DashboardWarning(
                    code="LOG_NOT_FOUND",
                    message="Power.log was not found. Configure the Hearthstone log directory.",
                )
            )
        return DashboardOut(
            profile=ProfileOut.model_validate(profile),
            profiles_total=profiles_total,
            stats=DashboardStats.model_validate(stats),
            agent=agent_status,
            disk=disk,
            recent_sessions=[SessionSummary.model_validate(row) for row in recent],
            recent_recordings=[RecordingOut.model_validate(row) for row in recordings],
            warnings=warnings,
        )

    def _disk(self) -> DiskUsage:
        usage = shutil.disk_usage(self._layout.root)
        percent = (usage.used / usage.total * 100.0) if usage.total else 0.0
        return DiskUsage(
            total_bytes=usage.total,
            used_bytes=usage.used,
            free_bytes=usage.free,
            percent_used=round(percent, 2),
        )
