from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from app.models.game import GameSession
from fastapi.testclient import TestClient


def _seed_game(
    client: TestClient,
    *,
    result_rank: int | None,
    recording_status: str = "COMPLETED",
    analysis_status: str = "PENDING",
) -> str:
    container = client.app.state.container
    profile_id = client.get("/api/v1/profiles").json()["active_profile_id"]
    with container.session_factory() as db:
        game = GameSession(
            profile_id=profile_id,
            started_at=datetime.now(UTC),
            ended_at=datetime.now(UTC),
            recording_status=recording_status,
            analysis_status=analysis_status,
            result_rank=result_rank,
            source="LOG",
            confidence=0.9,
        )
        db.add(game)
        db.commit()
        return game.id


@pytest.fixture
def recorded_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, bool]]:
    calls: list[tuple[str, str, bool]] = []

    def fake_analyze(
        self: Any, session_id: str, trigger: str = "MANUAL", force: bool = False
    ) -> dict[str, Any]:
        calls.append((session_id, trigger, force))
        return {}

    from app.services import analysis_service

    monkeypatch.setattr(analysis_service.AnalysisService, "analyze_session", fake_analyze)
    return calls


def test_analysis_queue_runs_each_session_once(
    client: TestClient, recorded_calls: list[tuple[str, str, bool]]
) -> None:
    agent = client.app.state.container.agent
    session_id = _seed_game(client, result_rank=1)

    async def run() -> None:
        agent.enqueue_auto_analysis(session_id)
        agent.enqueue_auto_analysis(session_id)
        await agent.flush_analysis_jobs()

    asyncio.run(run())

    assert recorded_calls == [(session_id, "AUTO_FIRST_PLACE", False)]


def test_analysis_queue_skips_ineligible_sessions(
    client: TestClient, recorded_calls: list[tuple[str, str, bool]]
) -> None:
    agent = client.app.state.container.agent
    already_analyzed = _seed_game(client, result_rank=1, analysis_status="COMPLETED")
    failed_recording = _seed_game(client, result_rank=1, recording_status="FAILED")

    async def run() -> None:
        agent.enqueue_auto_analysis(already_analyzed)
        agent.enqueue_auto_analysis(failed_recording)
        await agent.flush_analysis_jobs()

    asyncio.run(run())

    assert recorded_calls == []


def test_analysis_queue_recovery_only_enqueues_first_place(
    client: TestClient, recorded_calls: list[tuple[str, str, bool]]
) -> None:
    agent = client.app.state.container.agent
    winner = _seed_game(client, result_rank=1)
    runner_up = _seed_game(client, result_rank=2)

    async def run() -> None:
        agent._enqueue_pending_analyses()
        await agent.flush_analysis_jobs()

    asyncio.run(run())

    assert recorded_calls == [(winner, "AUTO_FIRST_PLACE", False)]
    assert all(session_id != runner_up for session_id, _t, _f in recorded_calls)
