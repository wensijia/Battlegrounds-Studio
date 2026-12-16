from __future__ import annotations

import asyncio
from datetime import timedelta

from app.models.analysis import AnalysisRun
from app.models.base import utcnow
from app.models.game import GameEvent, GameSession, Recording
from fastapi.testclient import TestClient


def test_first_place_finish_runs_automatic_analysis(client: TestClient) -> None:
    """A completed rank-1 session is persisted and analyzed automatically."""
    container = client.app.state.container  # type: ignore[attr-defined]
    with container.session_factory() as db:
        profile = container.profiles.active_profile()
        assert profile is not None
        started = utcnow() - timedelta(minutes=20)
        session = GameSession(
            profile_id=profile.id,
            started_at=started,
            ended_at=None,
            source="LOG",
            confidence=0.9,
            recording_status="COMPLETED",
        )
        db.add(session)
        db.flush()
        recording = Recording(
            session_id=session.id,
            profile_id=profile.id,
            status="COMPLETED",
            source="OBS",
            started_at=started,
            ended_at=utcnow(),
            duration_ms=900_000,
            file_size=1024,
            codec="h264",
            resolution="1920x1080",
            fps=60,
        )
        db.add(recording)
        for offset_ms, event_type, confidence, payload in (
            (0, "GAME_STARTED", 0.9, {}),
            (30_000, "COMBAT_STARTED", 0.5, {"turn": 6}),
            (60_000, "GAME_ENDED", 0.85, {"result": "WON", "turn": 12}),
            (60_100, "PLAYER_RESULT", 0.85, {"rank": 1, "turn": 12}),
        ):
            db.add(
                GameEvent(
                    session_id=session.id,
                    event_type=event_type,
                    event_time=started + timedelta(milliseconds=offset_ms),
                    source="POWER_LOG",
                    confidence=confidence,
                    payload_json=payload,
                    parser_version="power-log/1.1",
                )
            )
        db.commit()
        session_id = session.id
        recording_id = recording.id

    agent = container.agent
    agent._active_session_id = session_id
    agent._active_recording_id = recording_id
    agent._pending_rank = 1
    agent._pending_result = "WON"
    agent._pending_log_start = False

    async def finish() -> None:
        await agent._finish_session("GAME_ENDED", 1)
        await agent.flush_analysis_jobs()

    asyncio.run(finish())

    with container.session_factory() as db:
        stored = db.get(GameSession, session_id)
        assert stored is not None
        assert stored.result_rank == 1
        assert stored.stop_reason == "GAME_ENDED"
        assert stored.analysis_status == "COMPLETED"
        runs = db.query(AnalysisRun).filter_by(session_id=session_id).all()
        assert len(runs) == 1
        assert runs[0].trigger_kind == "AUTO_FIRST_PLACE"
        assert runs[0].status == "COMPLETED"
