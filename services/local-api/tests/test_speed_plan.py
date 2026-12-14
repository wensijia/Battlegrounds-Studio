from __future__ import annotations

from datetime import UTC, datetime

import pytest
from app.analysis.detector import is_key_event
from app.analysis.speed_plan import (
    COMBAT_NORMAL,
    COMBAT_RESULT,
    FINAL_COMBAT,
    IDLE,
    RECRUIT_KEY,
    RECRUIT_NORMAL,
    TARGET_UNREACHABLE,
    UNIFORM_SPEED,
    SpeedSegment,
    apply_manual_speeds,
    build_speed_plan,
)
from app.analysis.timeline import TimelineEntry
from app.domain.enums import GameEventType
from app.video.style import SpeedSpec
from pydantic import ValidationError

SESSION = "sess_speed"
TEMPLATE = "battlegrounds_full_replay"


def _entry(
    event_type: GameEventType | str,
    recording_ms: int,
    *,
    payload: dict | None = None,
    evidence: str = "DIRECT",
    is_key: bool | None = None,
) -> TimelineEntry:
    value = event_type.value if isinstance(event_type, GameEventType) else event_type
    data = payload or {}
    return TimelineEntry(
        event_id=f"evt_{value}_{recording_ms}",
        event_type=value,
        event_time=datetime.now(UTC),
        recording_ms=recording_ms,
        confidence=0.9,
        evidence_level=evidence,
        verification_status="VERIFIED",
        is_key=is_key if is_key is not None else is_key_event(value, data),
        payload=data,
    )


def _spec(**overrides) -> SpeedSpec:
    values = {
        "enabled": True,
        "strategy": "CONTENT_FIRST",
        "target_duration_ms": None,
        "max_speed": 8.0,
    }
    values.update(overrides)
    return SpeedSpec(**values)


def _plan(entries: list[TimelineEntry], duration_ms: int, spec: SpeedSpec, **kwargs):
    return build_speed_plan(
        session_id=SESSION,
        template_id=TEMPLATE,
        template_version="1.3.0",
        entries=entries,
        source_duration_ms=duration_ms,
        spec=spec,
        lead_in_ms=kwargs.get("lead_in_ms", 0),
        tail_ms=kwargs.get("tail_ms", 0),
    )


def _assert_contiguous(segments: list[SpeedSegment], duration_ms: int) -> None:
    assert segments, "plan must cover the recording"
    assert segments[0].source_start_ms == 0
    assert segments[-1].source_end_ms == duration_ms
    for previous, current in zip(segments, segments[1:], strict=False):
        assert previous.source_end_ms == current.source_start_ms
    for segment in segments:
        assert segment.source_end_ms > segment.source_start_ms
        assert segment.output_end_ms > segment.output_start_ms


def test_disabled_speed_policy_keeps_single_body_segment() -> None:
    plan = _plan([], 600_000, _spec(enabled=False))
    assert len(plan.segments) == 1
    assert plan.segments[0].segment_type == "BODY"
    assert plan.segments[0].speed == 1.0
    assert plan.segments[0].source_end_ms == 600_000
    assert plan.output_duration_ms == 600_000


def test_uniform_speed_plan_preserves_all_content() -> None:
    spec = _spec(enabled=False, uniform={"enabled": True, "speed": 3.0})
    plan = _plan(
        [_entry(GameEventType.COMBAT_STARTED, 10_000)],
        600_000,
        spec,
        lead_in_ms=4_500,
        tail_ms=7_000,
    )
    assert plan.strategy == UNIFORM_SPEED
    assert plan.target_duration_ms is None
    assert plan.reachable is True
    assert plan.warnings == []
    assert len(plan.segments) == 1
    segment = plan.segments[0]
    assert segment.segment_type == "BODY"
    assert segment.speed == 3.0
    assert segment.protected is False
    assert segment.speed_reason == "uniform_template"
    assert segment.source_start_ms == 0
    assert segment.source_end_ms == 600_000
    assert plan.body_output_ms == 200_000
    assert plan.output_duration_ms == 211_500


def test_uniform_and_segmented_speed_are_mutually_exclusive() -> None:
    with pytest.raises(ValidationError, match="mutually exclusive"):
        _spec(enabled=True, uniform={"enabled": True, "speed": 2.0})


def test_uniform_plan_manual_speed_uses_wide_bounds() -> None:
    spec = _spec(enabled=False, uniform={"enabled": True, "speed": 3.0})
    plan = _plan([], 600_000, spec)
    edit = {
        "source_start_ms": plan.segments[0].source_start_ms,
        "source_end_ms": plan.segments[0].source_end_ms,
        "speed": 4.5,
        "locked": False,
    }
    updated = apply_manual_speeds(plan, spec, [edit])
    assert updated.segments[0].speed == 4.5
    assert updated.output_duration_ms == round(600_000 / 4.5)


def test_long_idle_gap_is_accelerated() -> None:
    plan = _plan([], 600_000, _spec())
    _assert_contiguous(plan.segments, 600_000)
    assert plan.segments[0].segment_type == IDLE
    assert plan.segments[0].speed == 5.0
    assert plan.body_output_ms == 120_000
    assert plan.output_duration_ms == 120_000


def test_combat_is_protected_and_result_window_is_separate() -> None:
    entries = [
        _entry(GameEventType.COMBAT_STARTED, 100_000),
        _entry(GameEventType.COMBAT_ENDED, 160_000),
    ]
    plan = _plan(entries, 300_000, _spec())

    combat = next(
        segment for segment in plan.segments if segment.segment_type == COMBAT_NORMAL
    )
    assert combat.speed == 1.0
    assert combat.protected is True
    assert combat.protection_reason == "combat"

    result = next(
        segment for segment in plan.segments if segment.segment_type == COMBAT_RESULT
    )
    assert result.protected is False
    assert 160_000 <= result.source_start_ms <= 163_000

    _assert_contiguous(plan.segments, 300_000)


def test_final_combat_is_marked() -> None:
    entries = [
        _entry(GameEventType.COMBAT_STARTED, 100_000),
        _entry(GameEventType.COMBAT_ENDED, 160_000),
        _entry(GameEventType.GAME_ENDED, 170_000, payload={"result": "LOST"}),
    ]
    plan = _plan(entries, 200_000, _spec())
    final = next(
        segment for segment in plan.segments if segment.segment_type == FINAL_COMBAT
    )
    assert final.speed == 1.0
    assert final.protected is True
    assert final.protection_reason == "final_combat"


def test_key_event_window_protects_context() -> None:
    entries = [_entry(GameEventType.MINION_PURCHASED, 60_000)]
    plan = _plan(entries, 120_000, _spec())
    protected = next(
        segment for segment in plan.segments if segment.segment_type == RECRUIT_KEY
    )
    assert protected.source_start_ms == 57_000
    assert protected.source_end_ms == 63_000
    assert protected.speed == 1.0
    assert protected.event_refs == ["evt_MINION_PURCHASED_60000"]
    _assert_contiguous(plan.segments, 120_000)


def test_inferred_and_unknown_evidence_are_not_protected() -> None:
    entries = [
        _entry(GameEventType.MINION_PURCHASED, 60_000, evidence="INFERRED"),
        _entry(GameEventType.SHOP_REROLLED, 62_000, evidence="UNKNOWN"),
    ]
    plan = _plan(entries, 120_000, _spec())
    assert all(segment.segment_type != RECRUIT_KEY for segment in plan.segments)


def test_target_duration_raises_adjustable_speeds() -> None:
    plan = _plan(
        [],
        600_000,
        _spec(strategy="TARGET_DURATION", target_duration_ms=100_000),
    )
    assert plan.reachable is True
    assert plan.output_duration_ms <= 100_000
    assert plan.output_duration_ms >= 95_000
    assert plan.segments[0].speed > 5.0
    assert plan.segments[0].speed_reason == "target_adjusted"


def test_unreachable_target_reports_reason_without_deleting_content() -> None:
    plan = _plan(
        [],
        600_000,
        _spec(strategy="TARGET_DURATION", target_duration_ms=50_000),
    )
    assert plan.reachable is False
    codes = {warning.code for warning in plan.warnings}
    assert TARGET_UNREACHABLE in codes
    _assert_contiguous(plan.segments, 600_000)
    assert plan.output_duration_ms == 75_000


def test_full_video_target_accounts_for_intro_and_outro() -> None:
    plan = _plan(
        [],
        600_000,
        _spec(strategy="TARGET_DURATION", target_duration_ms=120_000),
        lead_in_ms=4_500,
        tail_ms=7_000,
    )
    assert plan.output_duration_ms <= 120_000
    assert plan.body_output_ms + 11_500 == plan.output_duration_ms
    assert plan.segments[0].output_start_ms == 4_500


def test_manual_override_respects_bounds_and_locks() -> None:
    plan = _plan([], 600_000, _spec())
    edit = plan.segments[0].model_dump()
    edit["speed"] = 4.0
    changed = apply_manual_speeds(plan, _spec(), [edit])
    assert changed.segments[0].speed == 4.0
    assert changed.body_output_ms == 150_000

    locked = changed.segments[0].model_dump()
    locked["locked"] = True
    locked_plan = apply_manual_speeds(changed, _spec(), [locked])
    blocked = locked_plan.segments[0].model_dump()
    blocked["speed"] = 5.0
    with pytest.raises(ValueError):
        apply_manual_speeds(locked_plan, _spec(), [blocked])

    too_fast = plan.segments[0].model_dump()
    too_fast["speed"] = 9.0
    with pytest.raises(ValueError):
        apply_manual_speeds(plan, _spec(), [too_fast])


def test_source_and_output_mapping_are_inverse() -> None:
    plan = _plan([], 600_000, _spec())
    output = plan.source_to_output_ms(300_000)
    assert output == 60_000
    assert plan.output_to_source_ms(output) == 300_000


def test_recruit_gap_uses_normal_speed() -> None:
    entries = [_entry(GameEventType.MINION_PURCHASED, ms) for ms in range(0, 60_000, 12_000)]
    plan = _plan(entries, 60_000, _spec())
    normal = [
        segment for segment in plan.segments if segment.segment_type == RECRUIT_NORMAL
    ]
    assert normal
    assert all(segment.speed == 2.0 for segment in normal)
