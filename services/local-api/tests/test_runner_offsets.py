from __future__ import annotations

import asyncio
from pathlib import Path

from app.agent.runner import live_game_offset
from app.agent.tailer import PowerLogTailer
from fastapi.testclient import TestClient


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
