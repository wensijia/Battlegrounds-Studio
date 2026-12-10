from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from app.core.config import AgentSettings, ObsSettings, Settings
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        env="test",
        data_root=tmp_path / "data",
        serve_frontend=False,
        log_level="WARNING",
        agent=AgentSettings(enabled=False),
        obs=ObsSettings(mode="mock"),
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client
