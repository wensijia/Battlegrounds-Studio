from __future__ import annotations

import os
import time
from pathlib import Path

from app.agent.log_discovery import _latest_session_dir


def _touch(directory: Path, offset: float = 0.0) -> None:
    ts = time.time() + offset
    os.utime(directory, (ts, ts))


def test_session_dir_with_power_log_wins(tmp_path: Path) -> None:
    logs = tmp_path / "Logs"
    logs.mkdir()
    with_power = logs / "Hearthstone_2026_01_01_00_00_00"
    with_power.mkdir()
    (with_power / "Power.log").write_text("CREATE_GAME", encoding="utf-8")
    empty = logs / "Hearthstone_2026_01_02_00_00_00"
    empty.mkdir()
    _touch(empty, 60)

    assert _latest_session_dir(logs) == with_power


def test_newest_empty_session_dir_is_watched_before_power_log(tmp_path: Path) -> None:
    logs = tmp_path / "Logs"
    logs.mkdir()
    old = logs / "Hearthstone_2026_01_01_00_00_00"
    old.mkdir()
    new = logs / "Hearthstone_2026_01_02_00_00_00"
    new.mkdir()
    _touch(old, 0)
    _touch(new, 60)

    # The game creates the launch folder before it writes Power.log on game
    # start; the agent must watch that folder instead of the bare Logs path.
    assert _latest_session_dir(logs) == new
    (new / "Power.log").write_text("CREATE_GAME", encoding="utf-8")
    assert _latest_session_dir(logs) == new


def test_direct_layout_is_not_treated_as_session_dir(tmp_path: Path) -> None:
    logs = tmp_path / "Logs"
    logs.mkdir()
    (logs / "Power.log").write_text("", encoding="utf-8")

    assert _latest_session_dir(logs) is None
