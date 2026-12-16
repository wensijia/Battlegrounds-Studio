from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.domain.enums import RenderOrientation, VideoTaskType
from app.video import cover as cover_module
from app.video.cover import render_cover
from app.video.style import (
    FULL_REPLAY_TEMPLATE_ID,
    CoverSpec,
    ReplayTemplate,
    TemplateRegistry,
)
from app.video.timeline import ClipSpec, SourceSpec, TimelineDocument
from PIL import Image


def _document() -> TimelineDocument:
    source = SourceSpec(
        path="source.mp4",
        duration_ms=30_000,
        width=1280,
        height=720,
        has_audio=True,
    )
    return TimelineDocument(
        session_id="session-cover",
        profile_id="profile-cover",
        template=VideoTaskType.FULL_MATCH,
        orientation=RenderOrientation.LANDSCAPE,
        width=1920,
        height=1080,
        source=source,
        clips=[ClipSpec(start_ms=0, end_ms=30_000)],
        title="完整对局 · 默认标题",
        subtitle="2026-12-15 20:00 · 默认副标题",
        created_at=datetime.now(UTC),
    )


def test_render_cover_uses_template_overrides_and_colors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []

    def fake_wrap(draw, text, font, width):  # type: ignore[no-untyped-def]
        seen.append(text)
        return [text]

    monkeypatch.setattr(cover_module, "_wrap", fake_wrap)
    spec = CoverSpec(
        title_override="自定义封面标题",
        subtitle_override="",
        show_brand=False,
        show_hero=False,
        show_rank=False,
        show_duration=False,
        show_date=False,
        show_evidence=False,
        background_top="#112233",
        background_bottom="#445566",
    )
    output = render_cover(
        _document(),
        tmp_path / "cover.png",
        meta={
            "hero": "测试英雄",
            "rank": 3,
            "duration": "1 分 05 秒",
            "date": "2026-12-15",
        },
        spec=spec,
    )
    assert output.is_file()
    image = Image.open(output).convert("RGB")
    assert image.size == (1280, 720)
    assert image.getpixel((0, 0)) == (17, 34, 51)
    assert image.getpixel((0, 719)) == (68, 85, 102)
    assert "自定义封面标题" in seen
    assert _document().subtitle in seen


def test_cover_spec_validates_colors() -> None:
    with pytest.raises(ValueError):
        CoverSpec(accent_color="orange")


def test_old_template_without_cover_defaults_to_enabled() -> None:
    builtin = TemplateRegistry().load(FULL_REPLAY_TEMPLATE_ID)
    payload = builtin.model_dump(mode="json")
    payload.pop("cover")
    restored = ReplayTemplate.model_validate(payload)
    assert restored.cover.enabled is True
    assert restored.cover.evidence_text
