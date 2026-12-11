from __future__ import annotations

from fastapi import APIRouter

from app.api import (
    agent,
    analysis,
    config,
    dashboard,
    health,
    logs,
    profiles,
    recordings,
    sessions,
    system,
    videos,
    ws,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(profiles.router)
api_router.include_router(config.router)
api_router.include_router(system.router)
api_router.include_router(dashboard.router)
api_router.include_router(sessions.router)
api_router.include_router(recordings.router)
api_router.include_router(analysis.router)
api_router.include_router(agent.router)
api_router.include_router(logs.router)
api_router.include_router(videos.router)
api_router.include_router(ws.router)
