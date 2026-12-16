from __future__ import annotations

import os
import shutil

import pytest
from app.core import tooling


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    tooling.reset_cache()
    yield
    tooling.reset_cache()


def test_resolve_tool_prefers_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BGS_FFMPEG_PATH", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: f"C:/tools/{name}")

    assert tooling.resolve_tool("ffmpeg") == "C:/tools/ffmpeg"


def test_resolve_tool_uses_env_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    binary = tmp_path / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    binary.write_bytes(b"")
    monkeypatch.setenv("BGS_FFPROBE_PATH", str(binary))
    monkeypatch.setattr(shutil, "which", lambda name: None)

    assert tooling.resolve_tool("ffprobe") == str(binary)


def test_resolve_tool_falls_back_to_known_locations(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    binary = tmp_path / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    binary.write_bytes(b"")
    monkeypatch.delenv("BGS_FFPROBE_PATH", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(tooling, "_fallback_candidates", lambda name: [binary])

    assert tooling.resolve_tool("ffprobe") == str(binary)


def test_resolve_tool_reports_missing_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BGS_FFPROBE_PATH", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(tooling, "_fallback_candidates", lambda name: [])

    assert tooling.resolve_tool("ffprobe") is None


def test_tooling_report_lists_both_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"C:/tools/{name}")

    report = tooling.tooling_report()

    assert report == {"ffmpeg": "C:/tools/ffmpeg", "ffprobe": "C:/tools/ffprobe"}


def test_missing_tool_is_not_rescanned_immediately(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    binary = tmp_path / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    binary.write_bytes(b"")
    monkeypatch.delenv("BGS_FFPROBE_PATH", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(tooling, "_fallback_candidates", lambda name: [])

    assert tooling.resolve_tool("ffprobe") is None

    monkeypatch.setattr(tooling, "_fallback_candidates", lambda name: [binary])
    assert tooling.resolve_tool("ffprobe") is None

    tooling.reset_cache()
    assert tooling.resolve_tool("ffprobe") == str(binary)
