from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from app.container import build_container
from app.core.config import Settings
from app.core.errors import ValidationError as DomainValidationError
from app.domain.enums import RenderOrientation, VideoTaskType
from app.models.base import utcnow
from app.models.game import GameSession, Recording
from app.video.qc import probe_media
from app.video.style import (
    FULL_REPLAY_TEMPLATE_ID,
    ReplayTemplate,
    TemplateRegistry,
    TimeSpliceGap,
    TimeSpliceRange,
    TimeSpliceSelection,
)
from app.video.time_splice import build_time_splice_plan
from pydantic import ValidationError as PydanticValidationError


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


def _splice_template(
    *,
    max_segments: int = 4,
    default_gap_mode: str = "FAST_FORWARD",
    default_gap_speed: float = 4.0,
) -> ReplayTemplate:
    config = TemplateRegistry().load(FULL_REPLAY_TEMPLATE_ID).model_dump(mode="json")
    config["speed"]["enabled"] = False
    config["speed"]["uniform"] = {"enabled": False, "speed": 2.0}
    config["opening"]["enabled"] = False
    config["interaction"]["enabled"] = False
    config["outro"]["mode"] = "none"
    config["hud"]["enabled"] = False
    config["time_splice"] = {
        "enabled": True,
        "max_segments": max_segments,
        "default_gap_mode": default_gap_mode,
        "default_gap_speed": default_gap_speed,
    }
    return ReplayTemplate.model_validate(config)


def _seed(container: object, source: Path) -> tuple[str, str]:
    profile = container.profiles.ensure_default()  # type: ignore[attr-defined]
    with container.session_factory() as db:  # type: ignore[attr-defined]
        session = GameSession(
            profile_id=profile.id,
            started_at=utcnow(),
            hero_name="测试英雄",
            result_rank=2,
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
                duration_ms=8000,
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
        db.commit()
        return session.id, profile.id


def _enable_splice(container: object, profile_id: str, **spec: object) -> None:
    resolved = container.templates.get(profile_id, FULL_REPLAY_TEMPLATE_ID)  # type: ignore[attr-defined]
    config = resolved.template.model_dump(mode="json")
    config["speed"]["enabled"] = False
    config["speed"]["uniform"] = {"enabled": False, "speed": 2.0}
    config["opening"]["enabled"] = False
    config["interaction"]["enabled"] = False
    config["outro"]["mode"] = "none"
    config["hud"]["enabled"] = False
    config["time_splice"] = {
        "enabled": True,
        "max_segments": 4,
        "default_gap_mode": "FAST_FORWARD",
        "default_gap_speed": 4.0,
        **spec,
    }
    container.templates.save(profile_id, FULL_REPLAY_TEMPLATE_ID, config)  # type: ignore[attr-defined]


def test_time_splice_spec_is_mutually_exclusive_with_speed() -> None:
    config = _splice_template().model_dump(mode="json")
    config["speed"]["uniform"] = {"enabled": True, "speed": 2.0}
    with pytest.raises(PydanticValidationError, match="mutually exclusive"):
        ReplayTemplate.model_validate(config)


def test_build_time_splice_plan_accelerates_unmarked_gaps() -> None:
    template = _splice_template()
    selection = TimeSpliceSelection(
        ranges=[
            TimeSpliceRange(start_ms=4000, end_ms=5000),
            TimeSpliceRange(start_ms=1000, end_ms=2000),
            TimeSpliceRange(start_ms=1500, end_ms=2500),
        ]
    )
    plan = build_time_splice_plan(
        session_id="sess_splice",
        template=template,
        selection=selection,
        source_duration_ms=8000,
    )
    assert plan.strategy == "TIME_SPLICE"
    assert plan.output_duration_ms == 3875
    assert [
        (item.source_start_ms, item.source_end_ms, item.speed, item.segment_type)
        for item in plan.segments
    ] == [
        (0, 1000, 4.0, "TIME_SPLICE_GAP"),
        (1000, 2500, 1.0, "TIME_SPLICE_KEEP"),
        (2500, 4000, 4.0, "TIME_SPLICE_GAP"),
        (4000, 5000, 1.0, "TIME_SPLICE_KEEP"),
        (5000, 8000, 4.0, "TIME_SPLICE_GAP"),
    ]


def test_build_time_splice_plan_remove_gaps_and_limits() -> None:
    template = _splice_template(max_segments=2)
    selection = TimeSpliceSelection(
        ranges=[
            TimeSpliceRange(start_ms=1000, end_ms=2000),
            TimeSpliceRange(start_ms=4000, end_ms=5000),
        ],
        gap_mode="REMOVE",
    )
    plan = build_time_splice_plan(
        session_id="sess_splice",
        template=template,
        selection=selection,
        source_duration_ms=8000,
    )
    assert plan.output_duration_ms == 2000
    assert [(item.source_start_ms, item.source_end_ms) for item in plan.segments] == [
        (1000, 2000),
        (4000, 5000),
    ]
    assert all(item.segment_type == "TIME_SPLICE_KEEP" for item in plan.segments)
    too_many = TimeSpliceSelection(
        ranges=[
            TimeSpliceRange(start_ms=0, end_ms=1000),
            TimeSpliceRange(start_ms=2000, end_ms=3000),
            TimeSpliceRange(start_ms=4000, end_ms=5000),
        ]
    )
    with pytest.raises(DomainValidationError) as error:
        build_time_splice_plan(
            session_id="sess_splice",
            template=template,
            selection=too_many,
            source_duration_ms=8000,
        )
    assert error.value.code == "TIME_SPLICE_TOO_MANY_RANGES"
    outside = TimeSpliceSelection(ranges=[TimeSpliceRange(start_ms=7000, end_ms=9000)])
    with pytest.raises(DomainValidationError) as error:
        build_time_splice_plan(
            session_id="sess_splice",
            template=template,
            selection=outside,
            source_duration_ms=8000,
        )
    assert error.value.code == "TIME_SPLICE_RANGE_INVALID"


def test_build_time_splice_plan_applies_each_gap_independently() -> None:
    template = _splice_template()
    selection = TimeSpliceSelection(
        ranges=[
            TimeSpliceRange(start_ms=1000, end_ms=2000),
            TimeSpliceRange(start_ms=4000, end_ms=5000),
        ],
        gaps=[
            TimeSpliceGap(start_ms=0, end_ms=1000, mode="FAST_FORWARD", speed=2.0),
            TimeSpliceGap(start_ms=2000, end_ms=4000, mode="REMOVE"),
            TimeSpliceGap(start_ms=5000, end_ms=8000, mode="FAST_FORWARD", speed=4.0),
        ],
    )
    plan = build_time_splice_plan(
        session_id="sess_splice",
        template=template,
        selection=selection,
        source_duration_ms=8000,
    )
    assert plan.output_duration_ms == 3250
    assert [
        (
            item.source_start_ms,
            item.source_end_ms,
            item.speed,
            item.segment_type,
        )
        for item in plan.segments
    ] == [
        (0, 1000, 2.0, "TIME_SPLICE_GAP"),
        (1000, 2000, 1.0, "TIME_SPLICE_KEEP"),
        (4000, 5000, 1.0, "TIME_SPLICE_KEEP"),
        (5000, 8000, 4.0, "TIME_SPLICE_GAP"),
    ]


def test_time_splice_gaps_must_align_with_every_unmarked_interval() -> None:
    template = _splice_template()
    ranges = [
        TimeSpliceRange(start_ms=1000, end_ms=2000),
        TimeSpliceRange(start_ms=4000, end_ms=5000),
    ]
    mismatched = [
        TimeSpliceSelection(
            ranges=ranges,
            gaps=[
                TimeSpliceGap(start_ms=0, end_ms=1000, mode="REMOVE"),
                TimeSpliceGap(start_ms=2000, end_ms=3999, mode="REMOVE"),
            ],
        ),
        TimeSpliceSelection(
            ranges=ranges,
            gaps=[TimeSpliceGap(start_ms=0, end_ms=1000, mode="REMOVE")],
        ),
        TimeSpliceSelection(
            ranges=ranges,
            gaps=[
                TimeSpliceGap(start_ms=5000, end_ms=8000, mode="REMOVE"),
                TimeSpliceGap(start_ms=0, end_ms=1000, mode="REMOVE"),
                TimeSpliceGap(start_ms=2000, end_ms=4000, mode="REMOVE"),
            ],
        ),
    ]
    for selection in mismatched:
        with pytest.raises(DomainValidationError) as error:
            build_time_splice_plan(
                session_id="sess_splice",
                template=template,
                selection=selection,
                source_duration_ms=8000,
            )
        assert error.value.code == "TIME_SPLICE_GAP_INVALID"

    with pytest.raises(PydanticValidationError):
        TimeSpliceGap(start_ms=1000, end_ms=2000, mode="FAST_FORWARD", speed=1.0)
    invalid_speed = TimeSpliceSelection.model_construct(
        ranges=ranges,
        gaps=[
            TimeSpliceGap.model_construct(start_ms=0, end_ms=1000, mode="FAST_FORWARD", speed=1.0),
            TimeSpliceGap(start_ms=2000, end_ms=4000, mode="REMOVE"),
            TimeSpliceGap(start_ms=5000, end_ms=8000, mode="REMOVE"),
        ],
    )
    with pytest.raises(DomainValidationError) as error:
        build_time_splice_plan(
            session_id="sess_splice",
            template=template,
            selection=invalid_speed,
            source_duration_ms=8000,
        )
    assert error.value.code == "TIME_SPLICE_SPEED_INVALID"


def test_time_splice_fast_forward_render(container, tmp_path: Path) -> None:
    source = _make_source(tmp_path / "source.mp4")
    session_id, profile_id = _seed(container, source)
    _enable_splice(container, profile_id)
    selection = TimeSpliceSelection(
        ranges=[
            TimeSpliceRange(start_ms=1000, end_ms=3000),
            TimeSpliceRange(start_ms=5000, end_ms=6000),
        ],
        gap_mode="FAST_FORWARD",
        gap_speed=4.0,
    )
    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
        time_splice=selection,
    )
    again = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
        time_splice=selection,
    )
    assert again.id == task.id
    assert task.params_json["time_splice"]["selection"]["gap_speed"] == 4.0
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message
    assert stored.timeline_json["speed_plan"]["strategy"] == "TIME_SPLICE"
    body = [segment for segment in stored.timeline_json["segments"] if segment["kind"] == "BODY"]
    assert [(item["source_start_ms"], item["source_end_ms"], item["speed"]) for item in body] == [
        (0, 1000, 4.0),
        (1000, 3000, 1.0),
        (3000, 5000, 4.0),
        (5000, 6000, 1.0),
        (6000, 8000, 4.0),
    ]
    media = probe_media(Path(stored.output_path or ""))
    assert media["has_audio"] is True
    assert 3_500 <= media["duration_ms"] <= 5_200


def test_time_splice_remove_single_keep_render(container, tmp_path: Path) -> None:
    source = _make_source(tmp_path / "source.mp4")
    session_id, profile_id = _seed(container, source)
    _enable_splice(container, profile_id)
    selection = TimeSpliceSelection(
        ranges=[TimeSpliceRange(start_ms=2000, end_ms=5000)],
        gap_mode="REMOVE",
    )
    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
        time_splice=selection,
    )
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message
    body = [segment for segment in stored.timeline_json["segments"] if segment["kind"] == "BODY"]
    assert len(body) == 1
    assert (body[0]["source_start_ms"], body[0]["source_end_ms"]) == (2000, 5000)
    media = probe_media(Path(stored.output_path or ""))
    assert media["has_audio"] is True
    assert 2_300 <= media["duration_ms"] <= 3_700


def test_time_splice_mixed_gap_render(container, tmp_path: Path) -> None:
    source = _make_source(tmp_path / "source.mp4")
    session_id, profile_id = _seed(container, source)
    _enable_splice(container, profile_id)
    selection = TimeSpliceSelection(
        ranges=[
            TimeSpliceRange(start_ms=1000, end_ms=2000),
            TimeSpliceRange(start_ms=4000, end_ms=5000),
        ],
        gaps=[
            TimeSpliceGap(start_ms=0, end_ms=1000, mode="FAST_FORWARD", speed=2.0),
            TimeSpliceGap(start_ms=2000, end_ms=4000, mode="REMOVE"),
            TimeSpliceGap(start_ms=5000, end_ms=8000, mode="FAST_FORWARD", speed=4.0),
        ],
    )
    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
        time_splice=selection,
    )
    assert task.params_json["time_splice"]["selection"]["gaps"] == [
        {"start_ms": 0, "end_ms": 1000, "mode": "FAST_FORWARD", "speed": 2.0},
        {"start_ms": 2000, "end_ms": 4000, "mode": "REMOVE", "speed": None},
        {"start_ms": 5000, "end_ms": 8000, "mode": "FAST_FORWARD", "speed": 4.0},
    ]
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message
    assert stored.timeline_json["speed_plan"]["strategy"] == "TIME_SPLICE"
    body = [segment for segment in stored.timeline_json["segments"] if segment["kind"] == "BODY"]
    assert [(item["source_start_ms"], item["source_end_ms"], item["speed"]) for item in body] == [
        (0, 1000, 2.0),
        (1000, 2000, 1.0),
        (4000, 5000, 1.0),
        (5000, 8000, 4.0),
    ]
    media = probe_media(Path(stored.output_path or ""))
    assert media["has_audio"] is True
    assert 2_800 <= media["duration_ms"] <= 4_100
