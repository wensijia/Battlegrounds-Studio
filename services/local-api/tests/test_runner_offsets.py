from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from pathlib import Path

from app.agent.parser import ParsedEvent
from app.agent.runner import live_game_offset
from app.agent.tailer import PowerLogTailer
from app.domain.enums import GameEventType, RecordingStatus, SessionSource
from app.models.base import utcnow
from app.models.game import GameEvent, GameSession, Recording
from fastapi.testclient import TestClient
from sqlalchemy import select


def _write(path: Path, lines: list[str]) -> bytes:
    data = "".join(f"{line}\n" for line in lines).encode("utf-8")
    path.write_bytes(data)
    return data


def test_live_game_returns_create_game_offset(tmp_path: Path) -> None:
    path = tmp_path / "Power.log"
    _write(
        path,
        [
            "D 12:00:00 - CREATE_GAME",
            "D 12:00:01 - TAG_CHANGE Entity=GameEntity tag=TURN value=1",
            "D 12:00:02 - TAG_CHANGE Entity=2 tag=PLAYSTATE value=PLAYING",
        ],
    )

    assert live_game_offset(path) == 0


def test_finished_game_is_not_replayed(tmp_path: Path) -> None:
    path = tmp_path / "Power.log"
    _write(
        path,
        [
            "D 12:00:00 - CREATE_GAME",
            "D 12:10:00 - TAG_CHANGE Entity=64 tag=PLAYSTATE value=WON",
        ],
    )

    assert live_game_offset(path) is None


def test_rewinds_to_latest_live_game(tmp_path: Path) -> None:
    path = tmp_path / "Power.log"
    second = "D 12:00:00 - CREATE_GAME"
    _write(
        path,
        [
            "D 11:00:00 - CREATE_GAME",
            "D 11:20:00 - TAG_CHANGE Entity=64 tag=PLAYSTATE value=LOST",
            "D 11:20:01 - padding",
            second,
            "D 12:00:01 - TAG_CHANGE Entity=GameEntity tag=TURN value=1",
        ],
    )

    offset = live_game_offset(path)
    assert offset is not None
    assert offset == path.read_bytes().index(second.encode("utf-8"))


def test_fresh_power_log_starts_at_beginning(
    client: TestClient, tmp_path: Path
) -> None:
    agent = client.app.state.container.agent
    path = tmp_path / "Power.log"
    _write(path, ["D 12:00:00 - CREATE_GAME", "D 12:00:01 - TAG_CHANGE"])

    tailer = agent._new_tailer(path)

    assert tailer.offset == 0


def test_late_attach_rewinds_to_live_game(
    client: TestClient, tmp_path: Path
) -> None:
    agent = client.app.state.container.agent
    path = tmp_path / "Power.log"
    _write(path, ["D 12:00:00 - CREATE_GAME", "D 12:00:01 - TAG_CHANGE"])
    agent._log_path = path
    agent._tailer = PowerLogTailer(path, offset=path.stat().st_size)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("D 12:00:02 - TAG_CHANGE Entity=GameEntity tag=TURN value=2\n")

    asyncio.run(agent._poll_log())

    assert agent._tailer is not None
    assert agent._tailer.offset == path.stat().st_size
    assert agent._active_session_id is not None


def test_power_tasklist_create_game_does_not_hide_gamestate(tmp_path: Path) -> None:
    path = tmp_path / "Power.log"
    game_state = "D 12:45:49 GameState.DebugPrintPower() - CREATE_GAME"
    _write(
        path,
        [
            "D 12:45:49 PowerTaskList.DebugPrintPower() -     CREATE_GAME",
            game_state,
            "D 12:45:50 GameState.DebugPrintPower() - TAG_CHANGE tag=TURN value=1",
        ],
    )

    offset = live_game_offset(path)
    assert offset == path.read_bytes().index(game_state.encode("utf-8"))


def test_power_tasklist_only_create_game_is_not_live(tmp_path: Path) -> None:
    path = tmp_path / "Power.log"
    _write(path, ["D 12:45:49 PowerTaskList.DebugPrintPower() -     CREATE_GAME"])

    assert live_game_offset(path) is None


def test_store_event_persists_evidence_and_raw_reference(
    client: TestClient, tmp_path: Path
) -> None:
    container = client.app.state.container
    profile_id = client.get("/api/v1/profiles").json()["active_profile_id"]
    with container.session_factory() as db:
        game = GameSession(
            profile_id=profile_id,
            started_at=datetime.now(UTC),
            recording_status="COMPLETED",
            analysis_status="PENDING",
            source="LOG",
            confidence=0.9,
        )
        db.add(game)
        db.commit()
        session_id = game.id

    agent = container.agent
    agent._active_session_id = session_id
    agent._log_path = tmp_path / "Power.log"
    event = ParsedEvent(
        GameEventType.REWARD_CANDIDATES_SHOWN,
        {"selection_confirmed": False, "event_time": datetime.now(UTC).isoformat()},
        confidence=0.6,
        raw_line="raw reward line",
        source_line_no=42,
    )
    asyncio.run(agent._store_event(event, True))

    with container.session_factory() as db:
        row = db.scalar(select(GameEvent).where(GameEvent.session_id == session_id))
        assert row is not None
        assert row.evidence_level == "OBSERVED"
        assert row.verification_status == "PARTIAL"
        assert row.raw_reference == f"{tmp_path / 'Power.log'}:42"
        assert row.source_line_no == 42
        assert row.raw_line == "raw reward line"


def test_game_end_schedules_short_recording_tail(client: TestClient) -> None:
    agent = client.app.state.container.agent
    container = client.app.state.container
    profile = container.profiles.active_profile()
    assert profile is not None
    with container.session_factory() as db:
        game = GameSession(profile_id=profile.id, started_at=datetime.now(UTC))
        db.add(game)
        db.commit()
        game_id = game.id
    agent._active_session_id = game_id
    agent._stop_due_monotonic = None
    before = time.monotonic()
    asyncio.run(
        agent._handle_events(
            [ParsedEvent(GameEventType.GAME_ENDED, {"result": "WON"}, 0.9, "")],
            False,
        )
    )
    assert agent._stop_due_monotonic is not None
    delay = agent._stop_due_monotonic - before
    assert 2.9 <= delay <= 4.0


def test_game_end_delay_is_configurable_and_does_not_need_scene_exit(
    client: TestClient,
) -> None:
    agent = client.app.state.container.agent
    container = client.app.state.container
    container.config.update({"capture_post_game_delay_seconds": 7.5})
    profile = container.profiles.active_profile()
    assert profile is not None
    with container.session_factory() as db:
        game = GameSession(profile_id=profile.id, started_at=datetime.now(UTC))
        db.add(game)
        db.commit()
        game_id = game.id
    agent._active_session_id = game_id
    agent._stop_due_monotonic = None
    before = time.monotonic()
    asyncio.run(
        agent._handle_events(
            [ParsedEvent(GameEventType.GAME_ENDED, {"result": "WON"}, 0.9, "")],
            False,
        )
    )
    assert agent._stop_due_monotonic is not None
    assert 7.4 <= agent._stop_due_monotonic - before <= 8.5
    assert not hasattr(agent, "_scene_tailer")


def test_log_session_waits_for_first_recruit(client: TestClient) -> None:
    agent = client.app.state.container.agent
    container = client.app.state.container

    asyncio.run(agent._begin_session(SessionSource.LOG, 0.9))
    assert agent._active_session_id is not None
    assert agent._recording_started_at is None
    with container.session_factory() as db:
        row = db.get(Recording, agent._active_recording_id)
        assert row is not None
        assert row.status == RecordingStatus.STARTING.value

    event = ParsedEvent(
        GameEventType.MINION_PURCHASED,
        {"event_time": utcnow().isoformat(), "minion_card_id": "BG_1"},
        0.8,
        "",
    )
    asyncio.run(agent._handle_events([event], False))

    assert agent._recording_started_at is not None
    assert agent._recorder.is_recording


def test_snapshot_purchase_does_not_start_recording(client: TestClient) -> None:
    agent = client.app.state.container.agent
    asyncio.run(agent._begin_session(SessionSource.LOG, 0.9))
    event = ParsedEvent(
        GameEventType.MINION_PURCHASED,
        {"event_time": utcnow().isoformat(), "snapshot": True},
        0.4,
        "",
    )
    asyncio.run(agent._handle_events([event], False))
    assert agent._recording_started_at is None


def test_fallback_session_starts_recording_immediately(client: TestClient) -> None:
    agent = client.app.state.container.agent
    asyncio.run(
        agent._begin_session(SessionSource.PROCESS_FALLBACK, 0.5, start_recording=True)
    )
    assert agent._recording_started_at is not None
