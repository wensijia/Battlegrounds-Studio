from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.agent import runner as runner_module
from app.agent.media import VideoMetadata
from app.agent.obs_recorder import (
    LEGACY_UNVERIFIED_MESSAGES,
    PENDING_VERIFICATION_PREFIX,
    FinalizeProbe,
)
from app.domain.enums import RecordingStatus
from app.models.game import GameSession, Recording
from fastapi.testclient import TestClient

LEGACY = LEGACY_UNVERIFIED_MESSAGES[0]


def _seed(
    client: TestClient,
    path: Path,
    *,
    recording_status: str,
    error_message: str | None,
    result_rank: int | None = None,
) -> tuple[str, str]:
    container = client.app.state.container
    profile_id = client.get("/api/v1/profiles").json()["active_profile_id"]
    with container.session_factory() as db:
        game = GameSession(
            profile_id=profile_id,
            started_at=datetime.now(UTC),
            ended_at=datetime.now(UTC),
            recording_status=recording_status,
            analysis_status="PENDING",
            result_rank=result_rank,
            source="LOG",
            confidence=0.9,
            error_message=error_message,
        )
        db.add(game)
        db.flush()
        rec = Recording(
            profile_id=profile_id,
            session_id=game.id,
            source="OBS",
            source_path=str(path),
            output_path=str(path),
            status=recording_status,
            error_message=error_message,
        )
        db.add(rec)
        db.commit()
        return game.id, rec.id


def _metadata(size: int) -> VideoMetadata:
    return VideoMetadata(
        duration_ms=600_000,
        codec="h264",
        width=2560,
        height=1440,
        fps=60.0,
        file_size=size,
        playable=True,
    )


def _patch_probe(
    monkeypatch: pytest.MonkeyPatch,
    metadata: VideoMetadata | None,
    reason: str | None,
) -> None:
    async def fake_probe(path: Path, timeout_seconds: float = 5.0) -> FinalizeProbe:
        return FinalizeProbe(metadata, reason, metadata.file_size if metadata else 42)

    monkeypatch.setattr(runner_module, "probe_finalized", fake_probe)


def test_unverified_recording_is_healed(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "rec.mkv"
    path.write_bytes(b"video")
    session_id, recording_id = _seed(
        client,
        path,
        recording_status=RecordingStatus.PENDING.value,
        error_message=f"{PENDING_VERIFICATION_PREFIX}OBS reported {path}",
    )
    container = client.app.state.container
    _patch_probe(monkeypatch, _metadata(1234), None)

    async def verify() -> None:
        await container.agent._verify_pending_recordings()
        await container.agent.flush_analysis_jobs()

    asyncio.run(verify())

    with container.session_factory() as db:
        rec = db.get(Recording, recording_id)
        game = db.get(GameSession, session_id)
        assert rec is not None and game is not None
        assert rec.status == RecordingStatus.COMPLETED.value
        assert rec.error_message is None
        assert rec.file_size == 1234
        assert rec.codec == "h264"
        assert rec.resolution == "2560x1440"
        assert game.recording_status == RecordingStatus.COMPLETED.value
        assert game.error_message is None


def test_legacy_failed_recording_is_healed(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "rec.mkv"
    path.write_bytes(b"video")
    session_id, recording_id = _seed(
        client,
        path,
        recording_status=RecordingStatus.FAILED.value,
        error_message=LEGACY,
    )
    container = client.app.state.container
    _patch_probe(monkeypatch, _metadata(99), None)

    async def verify() -> None:
        await container.agent._verify_pending_recordings()
        await container.agent.flush_analysis_jobs()

    asyncio.run(verify())

    with container.session_factory() as db:
        assert db.get(Recording, recording_id).status == RecordingStatus.COMPLETED.value
        assert db.get(GameSession, session_id).recording_status == (
            RecordingStatus.COMPLETED.value
        )


def test_verification_gives_up_with_reason(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "rec.mkv"
    path.write_bytes(b"video")
    session_id, recording_id = _seed(
        client,
        path,
        recording_status=RecordingStatus.PENDING.value,
        error_message=f"{PENDING_VERIFICATION_PREFIX}unverified",
    )
    container = client.app.state.container
    monkeypatch.setattr(runner_module, "VERIFY_MAX_ATTEMPTS", 1)
    monkeypatch.setattr(runner_module, "VERIFY_BACKOFF_SECONDS", 0.0)
    _patch_probe(monkeypatch, None, "ffprobe exited with code 1")

    asyncio.run(container.agent._verify_pending_recordings())

    with container.session_factory() as db:
        rec = db.get(Recording, recording_id)
        game = db.get(GameSession, session_id)
        assert rec is not None and game is not None
        assert rec.status == RecordingStatus.FAILED.value
        assert rec.error_message is not None
        assert "ffprobe exited with code 1" in rec.error_message
        assert game.recording_status == RecordingStatus.FAILED.value


def test_verification_ignores_recordings_without_path(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    profile_id = client.get("/api/v1/profiles").json()["active_profile_id"]
    with container.session_factory() as db:
        game = GameSession(
            profile_id=profile_id, started_at=datetime.now(UTC), source="LOG"
        )
        db.add(game)
        db.flush()
        rec = Recording(
            profile_id=profile_id,
            session_id=game.id,
            status=RecordingStatus.FAILED.value,
            error_message=f"{PENDING_VERIFICATION_PREFIX}unverified",
        )
        db.add(rec)
        db.commit()
        recording_id = rec.id

    async def fake_probe(path: Path, timeout_seconds: float = 5.0) -> FinalizeProbe:
        raise AssertionError("records without a path must not be probed")

    monkeypatch.setattr(runner_module, "probe_finalized", fake_probe)

    asyncio.run(container.agent._verify_pending_recordings())

    with container.session_factory() as db:
        assert db.get(Recording, recording_id).status == RecordingStatus.FAILED.value


def test_verified_first_place_starts_auto_analysis(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "win.mkv"
    path.write_bytes(b"video")
    session_id, _recording_id = _seed(
        client,
        path,
        recording_status=RecordingStatus.PENDING.value,
        error_message=f"{PENDING_VERIFICATION_PREFIX}unverified",
        result_rank=1,
    )
    container = client.app.state.container
    _patch_probe(monkeypatch, _metadata(10), None)

    calls: list[tuple[str, str, bool]] = []

    def fake_analyze(
        self: object, sid: str, trigger: str, force: bool = False
    ) -> dict[str, object]:
        calls.append((sid, trigger, force))
        return {}

    from app.services import analysis_service

    monkeypatch.setattr(analysis_service.AnalysisService, "analyze_session", fake_analyze)

    asyncio.run(container.agent._verify_pending_recordings())

    assert calls == [(session_id, "AUTO_FIRST_PLACE", False)]


def test_verified_non_first_place_skips_auto_analysis(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "loss.mkv"
    path.write_bytes(b"video")
    _seed(
        client,
        path,
        recording_status=RecordingStatus.PENDING.value,
        error_message=f"{PENDING_VERIFICATION_PREFIX}unverified",
        result_rank=6,
    )
    container = client.app.state.container
    _patch_probe(monkeypatch, _metadata(10), None)

    calls: list[str] = []

    def fake_analyze(
        self: object, sid: str, trigger: str, force: bool = False
    ) -> dict[str, object]:
        calls.append(sid)
        return {}

    from app.services import analysis_service

    monkeypatch.setattr(analysis_service.AnalysisService, "analyze_session", fake_analyze)

    asyncio.run(container.agent._verify_pending_recordings())

    assert calls == []


def test_agent_status_exposes_tools(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runner_module,
        "tooling_report",
        lambda: {"ffmpeg": "C:/ffmpeg/bin/ffmpeg.exe", "ffprobe": None},
    )

    payload = client.get("/api/v1/agent/status").json()

    assert payload["tools"]["ffmpeg"] == "C:/ffmpeg/bin/ffmpeg.exe"
    assert payload["tools"]["ffprobe"] is None
    assert payload["tools"]["missing"] == ["ffprobe"]
