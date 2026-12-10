from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.agent import AgentStatusOut
from app.schemas.common import DiskUsage, RecordingOut, SessionSummary
from app.schemas.profile import ProfileOut


class DashboardStats(BaseModel):
    sessions_total: int = 0
    sessions_today: int = 0
    recordings_total: int = 0
    recordings_today: int = 0
    storage_bytes: int = 0
    last_session_at: str | None = None


class DashboardWarning(BaseModel):
    code: str
    message: str


class DashboardOut(BaseModel):
    profile: ProfileOut | None
    profiles_total: int
    stats: DashboardStats
    agent: AgentStatusOut
    disk: DiskUsage
    recent_sessions: list[SessionSummary] = Field(default_factory=list)
    recent_recordings: list[RecordingOut] = Field(default_factory=list)
    warnings: list[DashboardWarning] = Field(default_factory=list)
