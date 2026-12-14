from __future__ import annotations

import hashlib
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.container import build_container
from app.core.config import Settings
from app.domain.enums import RenderOrientation, VideoTaskType
from app.models.base import utcnow
from app.models.game import GameEvent, GameSession, Recording
from app.models.video import Highlight
from app.video.qc import probe_media
from app.video.subtitles import write_ass
from app.video.templates import build_timeline
from app.video.timeline import (
    ClipSpec,
    SourceSpec,
    SubtitleCue,
    TimelineDocument,
)


def _make_source(path: Path, seconds: int = 8) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000",
            "-t",
            str(seconds),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
    )
    return path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seed(container: object, source: Path, duration_ms: int = 8000) -> tuple[str, str, str]:
    profile = container.profiles.ensure_default()  # type: ignore[attr-defined]
    template = container.templates.get(  # type: ignore[attr-defined]
        profile.id, "battlegrounds_full_replay"
    )
    config = template.template.model_dump(mode="json")
    speed = config.setdefault("speed", {})
    speed["enabled"] = False
    speed["uniform"] = {"enabled": False, "speed": 2.0}
    container.templates.save(  # type: ignore[attr-defined]
        profile.id, "battlegrounds_full_replay", config
    )
    with container.session_factory() as db:  # type: ignore[attr-defined]
        session = GameSession(
            profile_id=profile.id,
            started_at=utcnow(),
            hero_name="测试英雄",
            result_rank=1,
            recording_status="COMPLETED",
        )
        db.add(session)
        db.flush()
        db.add(
            Recording(
                profile_id=profile.id,
                session_id=session.id,
                source_path=str(source),
                output_path=str(source),
                duration_ms=duration_ms,
                file_size=source.stat().st_size,
                codec="h264",
                resolution="640x360",
                fps=30,
                status="COMPLETED",
                source="OBS",
                started_at=session.started_at,
                ended_at=utcnow(),
            )
        )
        for event_type, payload in (
            ("GAME_STARTED", {"turn": 1}),
            ("COMBAT_STARTED", {"turn": 3}),
            ("HERO_DAMAGED", {"delta": 9, "turn": 3}),
            ("GAME_ENDED", {"rank": 1, "result": "WON"}),
        ):
            db.add(
                GameEvent(
                    session_id=session.id,
                    event_type=event_type,
                    event_time=session.started_at,
                    confidence=0.9,
                    source="LOG",
                    is_key=True,
                    payload_json=payload,
                    parser_version="test",
                )
            )
        highlight = Highlight(
            session_id=session.id,
            profile_id=profile.id,
            start_ms=500,
            end_ms=3200,
            score=80,
            category="COMBAT",
            highlight_type="COMBAT",
            title="战斗高光",
            reason="测试片段",
            status="PROPOSED",
            confidence=0.9,
        )
        db.add(highlight)
        db.commit()
        return session.id, highlight.id, profile.id


@pytest.fixture()
def container(tmp_path: Path):
    settings = Settings(
        env="test",
        data_root=tmp_path / "data",
        serve_frontend=False,
        agent={"enabled": False},
    )
    instance = build_container(settings)
    yield instance
    instance.close()


def test_full_match_render_and_quality(container, tmp_path: Path) -> None:
    source = _make_source(tmp_path / "source.mp4")
    before = _sha(source)
    session_id, _highlight_id, profile_id = _seed(container, source)

    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
    )
    again = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
    )
    assert again.id == task.id
    assert task.idempotency_key

    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message
    assert stored.timeline_json["template"] == "battlegrounds_full_replay"
    assert stored.template_id == "battlegrounds_full_replay"
    assert [segment["kind"] for segment in stored.timeline_json["segments"]] == [
        "OPENING",
        "BODY",
        "INTERACTION",
        "OUTRO",
    ]
    output = Path(stored.output_path or "")
    assert output.is_file()
    media = probe_media(output)
    assert media["width"] == 640 and media["height"] == 360
    assert media["has_audio"] is True
    assert media["video_codec"] == "h264"
    assert media["duration_ms"] >= 19_000
    assert _sha(source) == before

    assets = container.videos.list_assets(profile_id, session_id=session_id)
    assert len(assets) == 1
    asset = assets[0]
    assert asset.quality_status in {"PASS", "WARN"}
    assert asset.template_id == "battlegrounds_full_replay"
    assert asset.cover_path and Path(asset.cover_path).is_file()
    checks = {check["name"]: check for check in asset.quality_report_json["checks"]}
    assert checks["integrated_loudness"]["ok"] is True
    assert checks["true_peak"]["ok"] is True
    assert asset.quality_report_json["loudness"]["integrated_lufs"] == pytest.approx(
        -14.0, abs=2.5
    )


def test_short_portrait_render(container, tmp_path: Path) -> None:
    source = _make_source(tmp_path / "source.mp4")
    session_id, highlight_id, profile_id = _seed(container, source)
    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.SHORT,
        orientation=RenderOrientation.PORTRAIT,
        highlight_id=highlight_id,
    )
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message
    media = probe_media(Path(stored.output_path or ""))
    assert media["width"] == 1080 and media["height"] == 1920
    assert stored.timeline_json["clips"][0]["start_ms"] == 500


def test_failure_retry_and_raw_preserved(container, tmp_path: Path) -> None:
    source = _make_source(tmp_path / "source.mp4")
    before = _sha(source)
    session_id, _highlight_id, profile_id = _seed(container, source)
    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
    )
    with container.session_factory() as db:
        recording = (
            db.query(Recording).filter(Recording.session_id == session_id).one()
        )
        recording.output_path = str(tmp_path / "missing.mp4")
        db.commit()
    container.videos.process_task(task.id)
    failed = container.videos.get_task(profile_id, task.id)
    assert failed.status == "FAILED"
    assert failed.error_code == "RECORDING_FILE_MISSING"
    assert container.videos.list_assets(profile_id, session_id=session_id) == []

    with container.session_factory() as db:
        recording = (
            db.query(Recording).filter(Recording.session_id == session_id).one()
        )
        recording.output_path = str(source)
        db.commit()
    retried = container.videos.retry_task(profile_id, task.id)
    assert retried.status == "QUEUED"
    container.videos.process_task(task.id)
    completed = container.videos.get_task(profile_id, task.id)
    assert completed.status == "COMPLETED"
    assert completed.retry_count == 1
    assert _sha(source) == before


def test_timeline_and_subtitles_are_valid(tmp_path: Path) -> None:
    source = _make_source(tmp_path / "source.mp4")
    document = TimelineDocument(
        session_id="sess_test",
        profile_id="prof_test",
        template=VideoTaskType.SHORT,
        orientation=RenderOrientation.LANDSCAPE,
        width=1920,
        height=1080,
        source=SourceSpec(
            path=str(source),
            duration_ms=4000,
            width=640,
            height=360,
            fps=30,
            has_audio=True,
        ),
        clips=[ClipSpec(start_ms=0, end_ms=4000)],
        subtitles=[
            SubtitleCue(start_ms=0, end_ms=1500, text="标题", style="Title"),
            SubtitleCue(start_ms=600, end_ms=2500, text="战斗开始 {x}"),
        ],
        title="测试",
        subtitle="副标题",
        created_at=datetime.now(UTC),
    )
    ass = write_ass(document, tmp_path / "out.ass")
    text = ass.read_text(encoding="utf-8-sig")
    assert "PlayResX: 1920" in text
    assert "0:00:00.60" in text
    assert "｛x｝" in text


def test_invalid_timeline_bounds_rejected() -> None:
    with pytest.raises(ValueError):
        TimelineDocument(
            session_id="s",
            profile_id="p",
            template=VideoTaskType.FULL_MATCH,
            orientation=RenderOrientation.LANDSCAPE,
            width=1080,
            height=1920,
            source=SourceSpec(
                path="x", duration_ms=1000, width=10, height=10, has_audio=False
            ),
            clips=[ClipSpec(start_ms=0, end_ms=1000)],
            created_at=datetime.now(UTC),
        )


def test_templates_include_evidence_cues(container, tmp_path: Path) -> None:
    source = _make_source(tmp_path / "source.mp4")
    session_id, _highlight_id, profile_id = _seed(container, source)
    with container.session_factory() as db:
        session = db.get(GameSession, session_id)
        recording = db.query(Recording).filter_by(session_id=session_id).one()
        events = db.query(GameEvent).filter_by(session_id=session_id).all()
        assert session and recording
        document = build_timeline(
            session=session,
            recording=recording,
            events=events,
            source=SourceSpec(
                path=str(source),
                duration_ms=4000,
                width=640,
                height=360,
                fps=30,
                has_audio=True,
            ),
            task_type=VideoTaskType.SHORT,
            orientation=RenderOrientation.LANDSCAPE,
        )
    assert any("英雄受到 9 点伤害" in cue.text for cue in document.subtitles)
    assert document.total_duration_ms() == 4000

def test_ten_sources_render_full_matches(container, tmp_path: Path) -> None:
    """Phase 4 acceptance: at least 10 test sources render complete videos."""
    base = _make_source(tmp_path / "base.mp4")
    before = _sha(base)
    rendered = 0
    for index in range(10):
        source = tmp_path / f"source-{index}.mp4"
        source.write_bytes(base.read_bytes())
        session_id, _highlight_id, profile_id = _seed(container, source)
        task = container.videos.create_task(
            profile_id=profile_id,
            session_id=session_id,
            task_type=VideoTaskType.FULL_MATCH,
            orientation=RenderOrientation.LANDSCAPE,
        )
        container.videos.process_task(task.id)
        stored = container.videos.get_task(profile_id, task.id)
        assert stored.status == "COMPLETED", stored.error_message
        output = Path(stored.output_path or "")
        assert output.is_file()
        media = probe_media(output)
        assert media["width"] == 640 and media["height"] == 360
        assert media["duration_ms"] >= 19_000
        rendered += 1
    assert rendered == 10
    assert _sha(base) == before
