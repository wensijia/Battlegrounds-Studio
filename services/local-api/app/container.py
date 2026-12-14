from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.agent.obs_recorder import Recorder
from app.agent.runner import CaptureAgent
from app.core.config import Settings
from app.core.db import create_db_engine, create_session_factory
from app.core.events import EventBus
from app.core.logging import get_logger
from app.core.paths import StorageLayout
from app.models.base import utcnow
from app.services.analysis_service import AnalysisService
from app.services.config_service import ConfigService
from app.services.dashboard_service import DashboardService
from app.services.log_service import LogService
from app.services.playback_plan_service import PlaybackPlanService
from app.services.profile_service import ProfileService
from app.services.session_service import SessionService
from app.services.system_service import SystemService
from app.services.template_service import TemplateService
from app.video.service import VideoService

logger = get_logger(__name__)

SERVICE_ROOT = Path(__file__).resolve().parents[1]


def run_migrations(settings: Settings) -> None:
    """Apply Alembic migrations to the configured database."""
    ini_path = SERVICE_ROOT / "alembic.ini"
    if not ini_path.is_file():
        raise RuntimeError(f"alembic.ini not found at {ini_path}")
    config = Config(str(ini_path))
    config.set_main_option("script_location", str(SERVICE_ROOT / "migrations"))
    assert settings.database_url is not None
    config.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(config, "head")
    logger.info("migrations_applied", database=settings.database_url)


@dataclass
class AppContainer:
    settings: Settings
    layout: StorageLayout
    engine: Engine
    session_factory: sessionmaker[Session]
    events: EventBus
    profiles: ProfileService
    config: ConfigService
    sessions: SessionService
    analysis: AnalysisService
    videos: VideoService
    templates: TemplateService
    plans: PlaybackPlanService
    logs: LogService
    system: SystemService
    dashboard: DashboardService
    recorder: Recorder
    agent: CaptureAgent
    started_at: datetime = field(default_factory=utcnow)

    def close(self) -> None:
        self.engine.dispose()


def build_container(settings: Settings) -> AppContainer:
    layout = StorageLayout(settings.data_root)
    layout.ensure()
    if settings.auto_migrate:
        run_migrations(settings)
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    events = EventBus()
    profiles = ProfileService(session_factory, layout)
    profiles.ensure_default()
    config = ConfigService(session_factory, settings)
    sessions = SessionService(session_factory)
    analysis = AnalysisService(settings, layout, session_factory)
    templates = TemplateService(session_factory)
    plans = PlaybackPlanService(session_factory, templates)
    videos = VideoService(settings, layout, session_factory, templates, plans)
    logs = LogService(settings)
    system = SystemService(settings, layout)
    recorder = Recorder(settings)
    agent = CaptureAgent(
        settings=settings,
        layout=layout,
        session_factory=session_factory,
        events=events,
        config=config,
        profiles=profiles,
        recorder=recorder,
    )
    dashboard = DashboardService(settings, layout, profiles, sessions)
    logger.info(
        "container_ready",
        data_root=str(settings.data_root),
        obs_mode=settings.obs.mode,
        agent_enabled=settings.agent.enabled,
    )
    return AppContainer(
        settings=settings,
        layout=layout,
        engine=engine,
        session_factory=session_factory,
        events=events,
        profiles=profiles,
        config=config,
        sessions=sessions,
        analysis=analysis,
        videos=videos,
        templates=templates,
        plans=plans,
        logs=logs,
        system=system,
        dashboard=dashboard,
        recorder=recorder,
        agent=agent,
    )
