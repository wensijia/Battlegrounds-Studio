from __future__ import annotations

from pathlib import Path

import pytest
from app.agent import obs_recorder
from app.agent.media import VideoMetadata


def _metadata(size: int, playable: bool) -> VideoMetadata:
    return VideoMetadata(
        duration_ms=15_000 if playable else 0,
        codec="h264" if playable else None,
        width=2560 if playable else None,
        height=1440 if playable else None,
        fps=60.0 if playable else None,
        file_size=size,
        playable=playable,
    )


@pytest.mark.asyncio
async def test_probe_finalized_waits_for_stable_playable_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "recording.mkv"
    target.write_bytes(b"partial")
    results = [_metadata(100, False), _metadata(100, True)]
    calls = 0

    async def fake_probe(path: Path, timeout_seconds: float = 30.0) -> VideoMetadata | None:
        nonlocal calls
        calls += 1
        if calls == 1:
            return None
        return results.pop(0)

    monkeypatch.setattr(obs_recorder, "probe_video", fake_probe)
    monkeypatch.setattr(obs_recorder, "FINALIZE_POLL_SECONDS", 0.01)

    metadata = await obs_recorder.probe_finalized(target, timeout_seconds=1.0)

    assert metadata is not None
    assert metadata.playable is True
    assert metadata.file_size == 100
    assert calls == 3
