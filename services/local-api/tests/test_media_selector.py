from __future__ import annotations

import asyncio
from pathlib import Path

from app.agent.media import probe_video, render_mock_recording


def test_media_probe_works_on_selector_event_loop(tmp_path: Path) -> None:
    """uvicorn --reload uses a Selector loop on Windows, which cannot spawn
    asyncio subprocesses. ffprobe/ffmpeg must still work through a thread."""

    target = tmp_path / "clip.mp4"

    async def run() -> tuple[int, bool]:
        meta = await render_mock_recording(target, 1.0)
        probed = await probe_video(target)
        return meta.duration_ms, bool(probed and probed.playable)

    loop = asyncio.SelectorEventLoop()
    try:
        duration_ms, playable = loop.run_until_complete(run())
    finally:
        loop.close()
    assert duration_ms >= 900
    assert playable is True
