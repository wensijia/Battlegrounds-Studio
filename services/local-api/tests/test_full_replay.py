from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.container import build_container
from app.core.config import Settings
from app.core.errors import ValidationError
from app.domain.enums import RenderOrientation, VideoTaskType
from app.models.base import utcnow
from app.models.game import GameSession, Recording
from app.video.qc import probe_media
from app.video.replay import (
    build_replay_args,
    build_replay_plan,
    prepare_replay_assets,
    resolve_output_size,
)
from app.video.service import _with_bgm_paths
from app.video.style import (
    FULL_REPLAY_TEMPLATE_ID,
    OutroSpec,
    TemplateRegistry,
)
from app.video.timeline import SourceSpec
from fastapi.testclient import TestClient
from PIL import Image, ImageStat

SOURCE_WIDTH = 640
SOURCE_HEIGHT = 360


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
            f"testsrc2=size={SOURCE_WIDTH}x{SOURCE_HEIGHT}:rate=30",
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


def _make_audio(path: Path, seconds: int = 5) -> Path:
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
            "sine=frequency=660:sample_rate=48000",
            "-t",
            str(seconds),
            "-c:a",
            "libmp3lame",
            str(path),
        ],
        check=True,
    )
    return path


def _make_image(path: Path) -> Path:
    image = Image.new("RGB", (1280, 720), (32, 20, 40))
    image.save(path, format="PNG")
    return path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def _seed(container: object, source: Path) -> tuple[str, str, int]:
    profile = container.profiles.ensure_default()  # type: ignore[attr-defined]
    with container.session_factory() as db:  # type: ignore[attr-defined]
        session = GameSession(
            profile_id=profile.id,
            started_at=utcnow(),
            hero_name="粉色测试英雄",
            result_rank=3,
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
                resolution=f"{SOURCE_WIDTH}x{SOURCE_HEIGHT}",
                fps=30,
                status="COMPLETED",
                source="OBS",
                started_at=session.started_at,
                ended_at=utcnow(),
            )
        )
        db.commit()
        return session.id, profile.id, 8000


def _override(container: object, profile_id: str, mutate) -> None:  # type: ignore[no-untyped-def]
    resolved = container.templates.get(profile_id, FULL_REPLAY_TEMPLATE_ID)  # type: ignore[attr-defined]
    config = resolved.template.model_dump(mode="json")
    speed = config.setdefault("speed", {})
    speed["enabled"] = False
    speed["uniform"] = {"enabled": False, "speed": 2.0}
    mutate(config)
    container.templates.save(profile_id, FULL_REPLAY_TEMPLATE_ID, config)  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("source_width", "source_height", "expected"),
    [
        (640, 360, (640, 360)),
        (1280, 720, (1280, 720)),
        (1920, 1080, (1920, 1080)),
        (2560, 1440, (1920, 1080)),
        (1024, 768, (1280, 720)),
    ],
)
def test_output_size_never_upscales(
    source_width: int, source_height: int, expected: tuple[int, int]
) -> None:
    template = TemplateRegistry().load(FULL_REPLAY_TEMPLATE_ID)
    source = SourceSpec(
        path="x",
        duration_ms=1000,
        width=source_width,
        height=source_height,
        has_audio=True,
    )
    assert resolve_output_size(source, template.output) == expected


def test_template_override_is_profile_scoped(container, tmp_path: Path) -> None:
    profile = container.profiles.ensure_default()
    other = container.profiles.create("Second Player")
    _override(
        container,
        profile.id,
        lambda config: config["opening"].update({"duration_ms": 5200}),
    )
    resolved = container.templates.get(profile.id, FULL_REPLAY_TEMPLATE_ID)
    assert resolved.is_override is True
    assert resolved.template.opening.duration_ms == 5200
    other_template = container.templates.get(other.id, FULL_REPLAY_TEMPLATE_ID)
    assert other_template.is_override is False
    assert other_template.template.opening.duration_ms == 4500
    listed = {item["id"]: item for item in container.templates.list(profile.id)}
    assert listed[FULL_REPLAY_TEMPLATE_ID]["is_override"] is True

    config = resolved.template.model_dump(mode="json")
    config["audio"]["tracks"][1]["enabled"] = True
    config["audio"]["tracks"][1]["path"] = str(tmp_path / "missing.mp3")
    with pytest.raises(ValidationError) as excinfo:
        container.templates.save(profile.id, FULL_REPLAY_TEMPLATE_ID, config)
    assert excinfo.value.code == "AUDIO_TRACK_MISSING"


def test_plan_honours_template_durations_and_audio_graph(
    container, tmp_path: Path
) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    bgm = _make_audio(tmp_path / "bgm.mp3")
    outro = _make_image(tmp_path / "outro.png")
    profile = container.profiles.ensure_default()

    def mutate(config: dict) -> None:  # type: ignore[type-arg]
        config["opening"]["duration_ms"] = 3000
        config["interaction"]["duration_ms"] = 1200
        config["interaction"]["lines"][0]["text"] = "感谢观看 · 记得点赞"
        config["outro"]["mode"] = "image"
        config["outro"]["asset_path"] = str(outro)
        config["outro"]["duration_ms"] = 2500
        config["audio"]["tracks"][1]["volume"] = 0.3
        config["audio"]["tracks"][1]["ducking"] = True

    _override(container, profile.id, mutate)
    template = _with_bgm_paths(
        container.templates.get(profile.id, FULL_REPLAY_TEMPLATE_ID).template,
        [str(bgm)],
    )

    source = SourceSpec(
        path=str(source_path),
        duration_ms=8000,
        width=SOURCE_WIDTH,
        height=SOURCE_HEIGHT,
        fps=30,
        has_audio=True,
    )
    session = GameSession(id="sess_plan", profile_id=profile.id, started_at=datetime.now(UTC))
    session.hero_name = "粉色测试英雄"
    session.result_rank = 3
    recording = Recording(started_at=datetime.now(UTC))
    plan = build_replay_plan(
        session=session, recording=recording, source=source, template=template
    )
    assert [segment.duration_ms for segment in plan.segments] == [3000, 8000, 1200, 2500]
    assert [segment.kind for segment in plan.segments] == [
        "OPENING",
        "BODY",
        "INTERACTION",
        "OUTRO",
    ]
    bgm_plan = next(track for track in plan.audio_tracks if track.id == "bgm_a")
    assert bgm_plan.volume == 0.3 and bgm_plan.ducking is True
    assert plan.placeholders["rank_line"] == "第 3 名"

    assets = prepare_replay_assets(plan, template, tmp_path / "assets")
    args = build_replay_args(
        plan, template, assets, tmp_path / "out.mp4", encoder="libx264"
    )
    graph = args[args.index("-filter_complex") + 1]
    assert "sidechaincompress" in graph
    assert "volume=0.300" in graph
    assert "afade=t=in" in graph
    assert "loudnorm=I=-14:TP=-1:LRA=11" in graph
    assert "alimiter=limit=0.7499:attack=5:release=50:level=false" in graph
    assert "concat=n=4:v=1:a=0" in graph
    assert "fade=t=out" in graph
    assert assets.outro_still == outro
    assert assets.opening_text and assets.opening_text.is_file()
    assert assets.hud and assets.hud.is_file()


def test_full_replay_render_with_bgm_and_image_outro(
    container, tmp_path: Path
) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    before = _sha(source_path)
    bgm = _make_audio(tmp_path / "bgm.mp3")
    outro = _make_image(tmp_path / "outro.png")
    session_id, profile_id, _duration = _seed(container, source_path)

    def mutate(config: dict) -> None:  # type: ignore[type-arg]
        config["outro"]["mode"] = "image"
        config["outro"]["asset_path"] = str(outro)

    _override(container, profile_id, mutate)
    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
        bgm_paths=[str(bgm)],
    )
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message
    assert stored.params_json["encoder"] in {"h264_nvenc", "libx264"}
    payload = stored.timeline_json
    assert payload["template"] == FULL_REPLAY_TEMPLATE_ID
    assert any(track["id"] == "bgm_a" for track in payload["audio_tracks"])
    assert payload["segments"][-1]["kind"] == "OUTRO"

    output = Path(stored.output_path or "")
    media = probe_media(output)
    assert media["duration_ms"] >= 19_000
    assert media["audio_codec"] == "aac"
    assert media["audio_sample_rate"] == 48000
    assert media["width"] == SOURCE_WIDTH and media["height"] == SOURCE_HEIGHT

    assets = container.videos.list_assets(profile_id, session_id=session_id)
    assert len(assets) == 1
    report = assets[0].quality_report_json
    assert report["status"] in {"PASS", "WARN"}
    assert report["loudness"] is not None
    assert abs(report["loudness"]["integrated_lufs"] + 14.0) <= 2.5
    assert report["loudness"]["true_peak_db"] <= -0.5
    assert _sha(source_path) == before

    # The end of the video fades to black and keeps the raw recording untouched.
    last_frame = tmp_path / "last.png"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-sseof",
            "-0.1",
            "-i",
            str(output),
            "-frames:v",
            "1",
            str(last_frame),
        ],
        check=True,
    )
    with Image.open(last_frame) as image:
        brightness = ImageStat.Stat(image.convert("L")).mean[0]
    assert brightness < 20


def test_bgm_track_can_be_muted_independently(
    container, tmp_path: Path
) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    bgm = _make_audio(tmp_path / "bgm.mp3")
    profile = container.profiles.ensure_default()

    def mutate(config: dict) -> None:  # type: ignore[type-arg]
        config["audio"]["tracks"][0]["volume"] = 0.0
        config["audio"]["tracks"][1]["ducking"] = False

    _override(container, profile.id, mutate)
    template = _with_bgm_paths(
        container.templates.get(profile.id, FULL_REPLAY_TEMPLATE_ID).template,
        [str(bgm)],
    )
    source = SourceSpec(
        path=str(source_path),
        duration_ms=8000,
        width=SOURCE_WIDTH,
        height=SOURCE_HEIGHT,
        has_audio=True,
    )
    session = GameSession(id="sess_mute", profile_id=profile.id, started_at=datetime.now(UTC))
    session.hero_name = "静音游戏原声"
    session.result_rank = None
    plan = build_replay_plan(
        session=session,
        recording=Recording(started_at=datetime.now(UTC)),
        source=source,
        template=template,
    )
    game = next(track for track in plan.audio_tracks if track.kind == "source")
    assert game.volume == 0.0
    assets = prepare_replay_assets(plan, template, tmp_path / "assets2")
    args = build_replay_args(plan, template, assets, tmp_path / "out.mp4", encoder="libx264")
    graph = args[args.index("-filter_complex") + 1]
    assert "volume=0.000" in graph
    assert "sidechaincompress" not in graph


def test_full_replay_renders_expected_silence(container, tmp_path: Path) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    session_id, profile_id, _duration = _seed(container, source_path)

    def mutate(config: dict) -> None:  # type: ignore[type-arg]
        for track in config["audio"]["tracks"]:
            track["enabled"] = False
            track["path"] = None

    _override(container, profile_id, mutate)
    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
    )
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message
    assert stored.timeline_json["audio_tracks"] == []

    media = probe_media(Path(stored.output_path or ""))
    assert media["has_audio"] is True
    assert media["audio_codec"] == "aac"
    report = container.videos.list_assets(profile_id, session_id=session_id)[
        0
    ].quality_report_json
    assert report["status"] == "PASS"
    assert report["expected_silence"] is True
    assert report["loudness"] is None


def test_two_bgm_tracks_crossfade(container, tmp_path: Path) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    bgm_a = _make_audio(tmp_path / "bgm-a.mp3")
    bgm_b = _make_audio(tmp_path / "bgm-b.mp3", seconds=4)
    profile = container.profiles.ensure_default()

    def mutate(config: dict) -> None:  # type: ignore[type-arg]
        config["audio"]["tracks"][1].update(
            {"start_ms": 0, "end_ms": 10000, "fade_out_ms": 2000}
        )
        config["audio"]["tracks"][2].update(
            {
                "start_ms": 8000,
                "end_ms": 19500,
                "fade_in_ms": 2000,
                "ducking": True,
            }
        )

    _override(container, profile.id, mutate)
    template = _with_bgm_paths(
        container.templates.get(profile.id, FULL_REPLAY_TEMPLATE_ID).template,
        [str(bgm_a), str(bgm_b)],
    )
    source = SourceSpec(
        path=str(source_path),
        duration_ms=8000,
        width=SOURCE_WIDTH,
        height=SOURCE_HEIGHT,
        has_audio=True,
    )
    session = GameSession(id="sess_bgm", profile_id=profile.id, started_at=datetime.now(UTC))
    session.hero_name = "双 BGM"
    session.result_rank = 1
    plan = build_replay_plan(
        session=session,
        recording=Recording(started_at=datetime.now(UTC)),
        source=source,
        template=template,
    )
    assert {track.id for track in plan.audio_tracks} >= {"game", "bgm_a", "bgm_b"}
    assets = prepare_replay_assets(plan, template, tmp_path / "assets-bgm")
    args = build_replay_args(plan, template, assets, tmp_path / "out.mp4", encoder="libx264")
    graph = args[args.index("-filter_complex") + 1]
    assert "adelay=8000:all=1" in graph
    assert "afade=t=out" in graph and "afade=t=in" in graph
    assert "amix=inputs=2:duration=longest:normalize=0[bgmmix]" in graph
    assert "sidechaincompress" in graph


def test_video_outro_is_planned_and_trimmed(container, tmp_path: Path) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    profile = container.profiles.ensure_default()

    def mutate(config: dict) -> None:  # type: ignore[type-arg]
        config["outro"].update(
            {
                "mode": "video",
                "asset_path": str(source_path),
                "duration_ms": 3000,
            }
        )

    _override(container, profile.id, mutate)
    template = container.templates.get(profile.id, FULL_REPLAY_TEMPLATE_ID).template
    source = SourceSpec(
        path=str(source_path),
        duration_ms=8000,
        width=SOURCE_WIDTH,
        height=SOURCE_HEIGHT,
        has_audio=True,
    )
    session = GameSession(
        id="sess_outro_video", profile_id=profile.id, started_at=datetime.now(UTC)
    )
    session.hero_name = "视频片尾"
    session.result_rank = 2
    plan = build_replay_plan(
        session=session,
        recording=Recording(started_at=datetime.now(UTC)),
        source=source,
        template=template,
    )
    assert plan.segments[-1].kind == "OUTRO"
    assert plan.segments[-1].duration_ms == 3000
    assets = prepare_replay_assets(plan, template, tmp_path / "assets-outro")
    assert assets.outro_video == source_path.resolve()
    args = build_replay_args(plan, template, assets, tmp_path / "out.mp4", encoder="libx264")
    graph = args[args.index("-filter_complex") + 1]
    assert "trim=duration=3.000,setpts=PTS-STARTPTS[outro]" in graph


def test_disabled_outro_is_omitted_from_plan_summary_and_assets(
    container, tmp_path: Path
) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    profile = container.profiles.ensure_default()
    assert OutroSpec(enabled=False, mode="image").asset_path is None

    def mutate(config: dict) -> None:  # type: ignore[type-arg]
        config["outro"].update(
            {
                "enabled": False,
                "mode": "image",
                "asset_path": str(tmp_path / "missing-outro.png"),
                "duration_ms": 3000,
            }
        )

    _override(container, profile.id, mutate)
    template = container.templates.get(profile.id, FULL_REPLAY_TEMPLATE_ID).template
    assert template.outro.active is False
    assert template.summary()["outro_ms"] == 0

    source = SourceSpec(
        path=str(source_path),
        duration_ms=8000,
        width=SOURCE_WIDTH,
        height=SOURCE_HEIGHT,
        has_audio=True,
    )
    session = GameSession(
        id="sess_outro_disabled", profile_id=profile.id, started_at=datetime.now(UTC)
    )
    plan = build_replay_plan(
        session=session,
        recording=Recording(started_at=datetime.now(UTC)),
        source=source,
        template=template,
    )
    assert all(segment.kind != "OUTRO" for segment in plan.segments)
    assets = prepare_replay_assets(plan, template, tmp_path / "assets-no-outro")
    assert assets.outro_still is None
    assert assets.outro_video is None


def test_full_replay_uses_speed_plan(container, tmp_path: Path) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    session_id, profile_id, _duration = _seed(container, source_path)

    config = container.templates.get(profile_id, FULL_REPLAY_TEMPLATE_ID)
    payload = config.template.model_dump(mode="json")
    payload["speed"].update(
        {
            "enabled": True,
            "uniform": {"enabled": False, "speed": 2.0},
            "strategy": "CONTENT_FIRST",
            "target_duration_ms": None,
        }
    )
    payload["opening"]["enabled"] = False
    payload["interaction"]["enabled"] = False
    payload["outro"]["enabled"] = False
    payload["hud"]["enabled"] = False
    container.templates.save(profile_id, FULL_REPLAY_TEMPLATE_ID, payload)

    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
    )
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message

    snapshot = stored.timeline_json
    assert snapshot["speed_plan"]["segments"]
    body = [segment for segment in snapshot["segments"] if segment["kind"] == "BODY"]
    assert body and all(segment["speed"] >= 1.0 for segment in body)
    assert any(segment["speed"] == 2.0 for segment in body)

    media = probe_media(Path(stored.output_path or ""))
    # 8s source at 2x with no opening/interaction/outro.
    assert 3_500 <= media["duration_ms"] <= 5_000
    asset = container.videos.list_assets(profile_id, session_id=session_id)[0]
    assert asset.quality_status in {"PASS", "WARN"}


def test_full_replay_can_disable_cover(container, tmp_path: Path) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    session_id, profile_id, _duration = _seed(container, source_path)

    def mutate(config: dict) -> None:  # type: ignore[type-arg]
        config["opening"]["enabled"] = False
        config["interaction"]["enabled"] = False
        config["outro"]["mode"] = "none"
        config["hud"]["enabled"] = False
        config["cover"]["enabled"] = False
        config["cover"]["title_override"] = "不应生成"

    _override(container, profile_id, mutate)
    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
    )
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message

    title = stored.timeline_json["title"]
    assert title.startswith("完整对局")
    assets = container.videos.list_assets(profile_id, session_id=session_id)
    assert len(assets) == 1
    assert assets[0].cover_path is None
    cover_path = (
        container.layout.covers_dir
        / profile_id
        / session_id
        / f"full-replay-{task.id[:8]}.png"
    )
    assert not cover_path.exists()


def test_long_filter_graph_uses_script_file(
    container, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.video.replay.FILTER_INLINE_LIMIT", 0)
    source_path = _make_source(tmp_path / "source.mp4")
    session_id, profile_id, _duration = _seed(container, source_path)

    config = container.templates.get(profile_id, FULL_REPLAY_TEMPLATE_ID)
    payload = config.template.model_dump(mode="json")
    payload["speed"].update(
        {
            "enabled": True,
            "uniform": {"enabled": False, "speed": 2.0},
            "strategy": "CONTENT_FIRST",
            "target_duration_ms": None,
        }
    )
    payload["opening"]["enabled"] = False
    payload["interaction"]["enabled"] = False
    payload["outro"]["mode"] = "none"
    payload["hud"]["enabled"] = False
    container.templates.save(profile_id, FULL_REPLAY_TEMPLATE_ID, payload)

    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
    )
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message

    work_dir = container.layout.run_dir / "render" / task.id
    script = work_dir / "filter_complex.txt"
    assert script.is_file()
    assert "concat=" in script.read_text(encoding="utf-8")
    assert (work_dir / "measure-filter.txt").is_file()


def test_custom_template_renders_full_match(container, tmp_path: Path) -> None:
    source_path = _make_source(tmp_path / "source.mp4")
    session_id, profile_id, _duration = _seed(container, source_path)

    base = container.templates.get(profile_id, FULL_REPLAY_TEMPLATE_ID)
    config = base.template.model_dump(mode="json")
    config["id"] = "custom_story"
    config["name"] = "自定义完整对局"
    config["opening"]["enabled"] = False
    config["interaction"]["enabled"] = False
    config["outro"]["mode"] = "none"
    config["hud"]["enabled"] = False
    config["speed"]["enabled"] = False
    config["speed"]["uniform"] = {"enabled": False, "speed": 2.0}
    container.templates.save(profile_id, "custom_story", config)

    task = container.videos.create_task(
        profile_id=profile_id,
        session_id=session_id,
        task_type=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
        template_id="custom_story",
    )
    assert task.template_id == "custom_story"
    container.videos.process_task(task.id)
    stored = container.videos.get_task(profile_id, task.id)
    assert stored.status == "COMPLETED", stored.error_message
    assert stored.template_id == "custom_story"
    assert stored.timeline_json["template"] == "custom_story"

    assets = container.videos.list_assets(profile_id, session_id=session_id)
    assert len(assets) == 1
    assert assets[0].template_id == "custom_story"
    media = probe_media(Path(stored.output_path or ""))
    assert media["duration_ms"] >= 8_000


def test_templates_api_exposes_and_saves_override(client: TestClient) -> None:
    listing = client.get("/api/v1/videos/templates")
    assert listing.status_code == 200
    items = {item["id"]: item for item in listing.json()}
    assert FULL_REPLAY_TEMPLATE_ID in items
    assert items[FULL_REPLAY_TEMPLATE_ID]["opening_ms"] == 4500
    assert items[FULL_REPLAY_TEMPLATE_ID]["is_override"] is False

    detail = client.get(f"/api/v1/videos/templates/{FULL_REPLAY_TEMPLATE_ID}")
    assert detail.status_code == 200
    payload = detail.json()["template"]
    assert payload["audio"]["target_lufs"] == -14.0
    assert payload["output"]["fps"] == 30
    assert payload["cover"]["enabled"] is True
    assert payload["cover"]["brand_text"] == "BATTLEGROUNDS STUDIO"

    payload["opening"]["duration_ms"] = 5000
    payload["cover"]["enabled"] = False
    payload["cover"]["title_override"] = "自定义标题"
    saved = client.put(
        f"/api/v1/videos/templates/{FULL_REPLAY_TEMPLATE_ID}", json=payload
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["is_override"] is True
    assert saved.json()["template"]["opening"]["duration_ms"] == 5000
    assert saved.json()["template"]["cover"]["enabled"] is False
    assert saved.json()["template"]["cover"]["title_override"] == "自定义标题"

    payload["id"] = "some_other_template"
    mismatch = client.put(
        f"/api/v1/videos/templates/{FULL_REPLAY_TEMPLATE_ID}", json=payload
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "TEMPLATE_ID_MISMATCH"


def test_templates_api_creates_and_deletes_custom_template(
    client: TestClient,
) -> None:
    base = client.get(f"/api/v1/videos/templates/{FULL_REPLAY_TEMPLATE_ID}")
    custom = json.loads(json.dumps(base.json()["template"]))
    custom["id"] = "custom_story"
    custom["name"] = "剧情剪辑"
    custom["description"] = "档案内自定义模板"
    custom["opening"]["lines"][0]["text"] = "自定义开场"

    invalid = json.loads(json.dumps(custom))
    invalid["opening"]["duration_ms"] = 999
    rejected = client.put("/api/v1/videos/templates/custom_story", json=invalid)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "VALIDATION_ERROR"

    created = client.put("/api/v1/videos/templates/custom_story", json=custom)
    assert created.status_code == 200, created.text
    assert created.json()["is_override"] is True

    listing = {
        item["id"]: item for item in client.get("/api/v1/videos/templates").json()
    }
    assert listing["custom_story"]["builtin"] is False
    assert listing["custom_story"]["is_override"] is True
    assert listing[FULL_REPLAY_TEMPLATE_ID]["builtin"] is True

    detail = client.get("/api/v1/videos/templates/custom_story")
    assert detail.status_code == 200
    assert detail.json()["template"]["name"] == "剧情剪辑"
    assert detail.json()["template"]["opening"]["lines"][0]["text"] == "自定义开场"

    removed = client.delete("/api/v1/videos/templates/custom_story")
    assert removed.status_code == 200, removed.text
    assert removed.json()["reverted_to_builtin"] is False
    assert client.get("/api/v1/videos/templates/custom_story").status_code == 404
    assert client.delete("/api/v1/videos/templates/custom_story").status_code == 404


def test_templates_api_delete_restores_builtin(client: TestClient) -> None:
    payload = client.get(f"/api/v1/videos/templates/{FULL_REPLAY_TEMPLATE_ID}").json()[
        "template"
    ]
    payload["opening"]["duration_ms"] = 5000
    client.put(f"/api/v1/videos/templates/{FULL_REPLAY_TEMPLATE_ID}", json=payload)

    removed = client.delete(f"/api/v1/videos/templates/{FULL_REPLAY_TEMPLATE_ID}")
    assert removed.status_code == 200
    assert removed.json()["reverted_to_builtin"] is True

    detail = client.get(f"/api/v1/videos/templates/{FULL_REPLAY_TEMPLATE_ID}")
    assert detail.json()["is_override"] is False
    assert detail.json()["template"]["opening"]["duration_ms"] == 4500
