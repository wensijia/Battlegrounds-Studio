from __future__ import annotations

from pathlib import Path

import pytest
from app.agent import obs_recorder
from app.agent.media import ProbeOutcome, VideoMetadata
from app.agent.obs_recorder import PENDING_VERIFICATION_PREFIX, Recorder
from app.core.config import ObsSettings, Settings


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


def _outcome(
    size: int | None, playable: bool, error: str | None = None
) -> ProbeOutcome:
    metadata = None if size is None else _metadata(size, playable)
    return ProbeOutcome(metadata, error)


@pytest.mark.asyncio
async def test_probe_finalized_waits_for_stable_playable_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "recording.mkv"
    target.write_bytes(b"partial")
    results = [_outcome(100, False), _outcome(100, True)]
    calls = 0

    async def fake_probe(path: Path, timeout_seconds: float = 30.0) -> ProbeOutcome:
        nonlocal calls
        calls += 1
        if calls == 1:
            return _outcome(None, False, "ffprobe exited with code 1")
        return results.pop(0)

    monkeypatch.setattr(obs_recorder, "probe_video_detailed", fake_probe)
    monkeypatch.setattr(obs_recorder, "FINALIZE_POLL_SECONDS", 0.01)

    probe = await obs_recorder.probe_finalized(target, timeout_seconds=1.0)

    assert probe.metadata is not None
    assert probe.metadata.playable is True
    assert probe.metadata.file_size == 100
    assert probe.reason is None
    assert calls == 3


@pytest.mark.asyncio
async def test_probe_finalized_reports_reason_when_file_is_never_readable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "recording.mkv"
    target.write_bytes(b"data")
    reason = "ffprobe was not found. Install FFmpeg or set BGS_FFPROBE_PATH."

    async def fake_probe(path: Path, timeout_seconds: float = 30.0) -> ProbeOutcome:
        return _outcome(None, False, reason)

    monkeypatch.setattr(obs_recorder, "probe_video_detailed", fake_probe)
    monkeypatch.setattr(obs_recorder, "FINALIZE_POLL_SECONDS", 0.01)

    probe = await obs_recorder.probe_finalized(target, timeout_seconds=0.05)

    assert probe.metadata is None
    assert probe.reason == reason
    assert probe.file_size == 4


class _FakeClient:
    is_connected = True
    server_version = "fake"

    def __init__(self, path: Path) -> None:
        self._path = path

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    async def start_record(self, session_id: str | None = None) -> None:
        return None

    async def stop_record(self) -> str | None:
        return str(self._path)

    async def get_version(self) -> dict[str, object]:
        return {}

    async def get_record_status(self) -> dict[str, object]:
        return {"outputActive": False}


@pytest.mark.asyncio
async def test_stop_keeps_recording_pending_when_file_cannot_be_verified(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "recording.mkv"
    target.write_bytes(b"recording-bytes")
    settings = Settings(obs=ObsSettings(mode="auto", finalize_timeout_seconds=0.01))
    recorder = Recorder(settings, client=_FakeClient(target))  # type: ignore[arg-type]

    async def fake_probe(path: Path, timeout_seconds: float = 20.0) -> obs_recorder.FinalizeProbe:
        return obs_recorder.FinalizeProbe(None, "ffprobe exited with code 1", 15)

    monkeypatch.setattr(obs_recorder, "probe_finalized", fake_probe)

    await recorder.start("sess_test")
    result = await recorder.stop()

    assert result.source_path == target
    assert result.metadata is None
    assert result.file_size == 15
    assert result.error is not None
    assert result.error.startswith(PENDING_VERIFICATION_PREFIX)
    assert "ffprobe exited with code 1" in result.error


@pytest.mark.asyncio
async def test_stop_fails_when_obs_reports_no_file(tmp_path: Path) -> None:
    settings = Settings(obs=ObsSettings(mode="auto"))
    recorder = Recorder(settings, client=_FakeClient(tmp_path / "missing.mkv"))  # type: ignore[arg-type]

    class _NoPathClient(_FakeClient):
        async def stop_record(self) -> str | None:
            return None

    recorder._client = _NoPathClient(tmp_path / "missing.mkv")  # type: ignore[assignment]
    await recorder.start("sess_test")
    result = await recorder.stop()

    assert result.source_path is None
    assert result.error == "OBS did not report an output file"


class _FlakyClient(_FakeClient):
    """Fails the first ``failures`` StartRecord calls like a stale OBS output."""

    def __init__(self, path: Path, failures: int) -> None:
        super().__init__(path)
        self.failures = failures
        self.starts = 0

    async def start_record(self, session_id: str | None = None) -> None:
        self.starts += 1
        if self.failures:
            self.failures -= 1
            raise obs_recorder.ObsRequestError(
                "OBS rejected StartRecord: unknown error"
            )


@pytest.mark.asyncio
async def test_start_retries_with_a_fresh_connection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = _FlakyClient(tmp_path / "rec.mkv", failures=2)
    settings = Settings(obs=ObsSettings(mode="auto", start_retry_seconds=0.0))
    recorder = Recorder(settings, client=client)  # type: ignore[arg-type]
    monkeypatch.setattr(obs_recorder, "build_obs_client", lambda _settings: client)

    source = await recorder.start("sess_test")

    assert source == obs_recorder.RecordingSource.OBS
    assert recorder.is_recording is True
    assert client.starts == 3


@pytest.mark.asyncio
async def test_start_raises_after_all_attempts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = _FlakyClient(tmp_path / "rec.mkv", failures=99)
    settings = Settings(
        obs=ObsSettings(mode="auto", start_attempts=2, start_retry_seconds=0.0)
    )
    recorder = Recorder(settings, client=client)  # type: ignore[arg-type]
    monkeypatch.setattr(obs_recorder, "build_obs_client", lambda _settings: client)

    with pytest.raises(obs_recorder.ObsRequestError):
        await recorder.start("sess_test")

    assert recorder.is_recording is False
    assert client.starts == 2


class _AdoptableClient(_FakeClient):
    """OBS already recording before the agent asked to start."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.starts = 0

    async def get_record_status(self) -> dict[str, object]:
        return {"outputActive": True}

    async def start_record(self, session_id: str | None = None) -> None:
        self.starts += 1
        raise obs_recorder.ObsRequestError("OBS rejected StartRecord: unknown error")


@pytest.mark.asyncio
async def test_start_adopts_an_active_recording(tmp_path: Path) -> None:
    client = _AdoptableClient(tmp_path / "rec.mkv")
    settings = Settings(obs=ObsSettings(mode="auto"))
    recorder = Recorder(settings, client=client)  # type: ignore[arg-type]

    source = await recorder.start("sess_test")

    assert source == obs_recorder.RecordingSource.OBS
    assert recorder.is_recording is True
    assert client.starts == 0
