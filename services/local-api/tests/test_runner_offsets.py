from __future__ import annotations

from pathlib import Path

from app.agent.runner import live_game_offset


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
