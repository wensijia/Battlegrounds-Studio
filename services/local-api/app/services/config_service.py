from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.paths import validate_external_directory
from app.models.system import SystemConfig
from app.schemas.config import RuntimeConfig, runtime_config_from_settings

FIELD_TO_KEY: dict[str, str] = {
    "capture_auto_record": "capture.auto_record",
    "capture_fallback_record": "capture.fallback_record",
    "capture_fallback_seconds": "capture.fallback_seconds",
    "capture_poll_seconds": "capture.poll_seconds",
    "capture_post_game_max_wait_seconds": "capture.post_game_max_wait_seconds",
    "capture_log_dir": "capture.log_dir",
    "privacy_keep_raw_lines": "privacy.keep_raw_lines",
    "ui_theme": "ui.theme",
}
KEY_TO_FIELD = {value: key for key, value in FIELD_TO_KEY.items()}
SCOPE = "global"


class ConfigService:
    def __init__(self, session_factory: sessionmaker[Session], settings: Settings) -> None:
        self._session_factory = session_factory
        self._settings = settings

    def defaults(self) -> RuntimeConfig:
        return runtime_config_from_settings(self._settings)

    def values(self) -> RuntimeConfig:
        base = self.defaults().model_dump()
        with self._session_factory() as session:
            rows = session.scalars(
                select(SystemConfig).where(SystemConfig.scope == SCOPE)
            ).all()
        for row in rows:
            field = KEY_TO_FIELD.get(row.config_key)
            if field is not None and row.value_json is not None:
                base[field] = row.value_json
        return RuntimeConfig.model_validate(base)

    def get(self, field: str) -> Any:
        return getattr(self.values(), field)

    def update(self, patch: dict[str, Any]) -> RuntimeConfig:
        current = self.values()
        proposed = current.model_dump()
        for field, value in patch.items():
            if field not in FIELD_TO_KEY:
                continue
            proposed[field] = value
        validated = RuntimeConfig.model_validate(proposed)
        if validated.capture_log_dir:
            # Reject non-existing directories at the API boundary.
            validate_external_directory(validated.capture_log_dir)
        with self._session_factory() as session:
            for field, value in patch.items():
                key = FIELD_TO_KEY.get(field)
                if key is None:
                    continue
                row = session.scalars(
                    select(SystemConfig).where(
                        SystemConfig.scope == SCOPE,
                        SystemConfig.config_key == key,
                    )
                ).first()
                if row is None:
                    row = SystemConfig(scope=SCOPE, config_key=key, value_json=value)
                    session.add(row)
                else:
                    row.value_json = value
            session.commit()
        return validated
