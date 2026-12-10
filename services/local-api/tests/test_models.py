from __future__ import annotations

from datetime import UTC, datetime

from app.models import GameEvent, GameSession
from app.models.base import utcnow
from fastapi.testclient import TestClient


def test_game_event_persists_without_explicit_created_at(client: TestClient) -> None:
    profile = client.get("/api/v1/profiles").json()["items"][0]
    container = client.app.state.container
    with container.session_factory() as session:
        game = GameSession(profile_id=profile["id"], started_at=utcnow())
        session.add(game)
        session.flush()
        event = GameEvent(
            session_id=game.id,
            event_type="GAME_STARTED",
            event_time=datetime.now(UTC),
            parser_version="test/1.0",
        )
        session.add(event)
        session.commit()
        event_id = event.id

    with container.session_factory() as session:
        stored = session.get(GameEvent, event_id)
        assert stored is not None
        assert stored.created_at is not None
