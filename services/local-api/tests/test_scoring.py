from __future__ import annotations

from datetime import UTC, datetime

from app.analysis.rules import default_rules
from app.analysis.scoring import score_timeline
from app.analysis.timeline import TimelineEntry


def _entry(event_id: str, kind: str, ms: int, **payload: object) -> TimelineEntry:
    return TimelineEntry(
        event_id=event_id,
        event_type=kind,
        event_time=datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
        recording_ms=ms,
        confidence=0.8,
        evidence_level="DIRECT",
        verification_status="VERIFIED",
        is_key=True,
        payload=dict(payload),
    )


def test_scoring_builds_bounded_explainable_segment() -> None:
    timeline = [
        _entry("1", "GAME_STARTED", 0, turn=1),
        _entry("2", "COMBAT_STARTED", 20_000, turn=8),
        _entry("3", "HERO_DAMAGED", 21_000, turn=8, delta=14),
        _entry("4", "COMBAT_ENDED", 24_000, turn=8),
        _entry("5", "GAME_ENDED", 58_000, turn=12, result="LOST"),
    ]
    segments = score_timeline(timeline, default_rules(), 60_000)
    assert segments
    segment = segments[0]
    assert 0 <= segment.start_ms < segment.end_ms <= 60_000
    assert segment.score >= 35
    assert segment.reason
    assert segment.event_ids
    assert "战斗" in segment.reason or "受创" in segment.reason


def test_scoring_never_exceeds_recording_bounds() -> None:
    timeline = [
        _entry("1", "COMBAT_STARTED", 500, turn=3),
        _entry("2", "HERO_DAMAGED", 700, turn=3, delta=9),
    ]
    segments = score_timeline(timeline, default_rules(), 4_000)
    assert segments
    for segment in segments:
        assert segment.start_ms >= 0
        assert segment.end_ms <= 4_000
        assert segment.end_ms - segment.start_ms >= 4_000


def test_scoring_returns_empty_for_no_key_events() -> None:
    timeline = [_entry("1", "GAME_STARTED", 100, turn=1)]
    assert score_timeline(timeline, default_rules(), 10_000) == []


def test_scoring_ignores_reconnect_snapshot_events() -> None:
    timeline = [
        _entry("1", "COMBAT_STARTED", 20_000, turn=8, snapshot=True),
        _entry("2", "HERO_DAMAGED", 21_000, turn=8, delta=20, snapshot=True),
        _entry("3", "COMBAT_ENDED", 24_000, turn=8, snapshot=True),
    ]
    assert score_timeline(timeline, default_rules(), 60_000) == []


def test_observed_unconfirmed_reward_is_not_a_deterministic_highlight() -> None:
    entry = _entry(
        "r1",
        "REWARD_CANDIDATES_SHOWN",
        10_000,
        selection_confirmed=False,
        candidates=[{"card_id": "BG28_Reward_513"}],
    )
    entry = TimelineEntry(
        event_id=entry.event_id,
        event_type=entry.event_type,
        event_time=entry.event_time,
        recording_ms=entry.recording_ms,
        confidence=0.6,
        evidence_level="OBSERVED",
        verification_status="PARTIAL",
        is_key=True,
        payload=entry.payload,
    )
    assert score_timeline([entry], default_rules(), 60_000) == []
