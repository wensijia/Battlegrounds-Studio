"""Speed planning: turn a recording timeline into protected, sped-up segments.

The planner is a pure function of Phase 3 events, the recording duration and the
speed policy stored in the replay template. It never deletes footage: the body is
partitioned into contiguous segments that cover the whole recording.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.analysis.detector import is_key_event
from app.analysis.timeline import TimelineEntry
from app.domain.enums import GameEventType
from app.video.style import SpeedSpec

PLAN_VERSION = "1.0"
MAX_SEGMENTS = 120

BODY = "BODY"
RECRUIT_KEY = "RECRUIT_KEY"
RECRUIT_NORMAL = "RECRUIT_NORMAL"
RECRUIT_THINKING = "RECRUIT_THINKING"
IDLE = "IDLE"
COMBAT_NORMAL = "COMBAT_NORMAL"
COMBAT_KEY = "COMBAT_KEY"
COMBAT_RESULT = "COMBAT_RESULT"
FINAL_COMBAT = "FINAL_COMBAT"

# Hard bounds mirror SpeedProfileSpec; manual edits are validated against them.
TYPE_SPEED_BOUNDS: dict[str, tuple[float, float]] = {
    BODY: (1.0, 1.0),
    RECRUIT_KEY: (1.0, 1.5),
    RECRUIT_NORMAL: (1.5, 3.0),
    RECRUIT_THINKING: (2.0, 5.0),
    IDLE: (3.0, 8.0),
    COMBAT_NORMAL: (1.0, 1.0),
    COMBAT_KEY: (1.0, 1.0),
    COMBAT_RESULT: (1.0, 1.5),
    FINAL_COMBAT: (1.0, 1.0),
}

PROTECTED_EVENT_TYPES = {
    GameEventType.GAME_STARTED.value,
    GameEventType.MINION_PURCHASED.value,
    GameEventType.MINION_SOLD.value,
    GameEventType.SHOP_REROLLED.value,
    GameEventType.TRIPLE_CREATED.value,
    GameEventType.REWARD_CANDIDATES_SHOWN.value,
    GameEventType.HERO_DAMAGED.value,
    GameEventType.COMBAT_STARTED.value,
    GameEventType.COMBAT_ENDED.value,
    GameEventType.GAME_ENDED.value,
    GameEventType.PLAYER_RESULT.value,
}

LOW_EVIDENCE = "INFERRED"
UNKNOWN_EVIDENCE = "UNKNOWN"

TARGET_UNREACHABLE = "TARGET_UNREACHABLE_PROTECTED"
TARGET_BELOW_MINIMUM = "TARGET_BELOW_MINIMUM"
TARGET_ABOVE_NATURAL = "TARGET_ABOVE_NATURAL"
TARGET_MANUAL_OVERSHOOT = "TARGET_OVERSHOOT_MANUAL"
SEGMENTS_MERGED = "SEGMENTS_MERGED"
UNIFORM_SPEED = "UNIFORM_SPEED"


class SpeedSegment(BaseModel):
    index: int = 0
    source_start_ms: int
    source_end_ms: int
    output_start_ms: int = 0
    output_end_ms: int = 0
    speed: float
    segment_type: str
    protected: bool = False
    protection_reason: str | None = None
    speed_reason: str = "default"
    event_refs: list[str] = Field(default_factory=list)
    locked: bool = False

    @property
    def source_duration_ms(self) -> int:
        return self.source_end_ms - self.source_start_ms

    @property
    def output_duration_ms(self) -> int:
        return self.output_end_ms - self.output_start_ms


class PlanWarning(BaseModel):
    code: str
    detail: dict[str, Any] = Field(default_factory=dict)


class PlaybackPlan(BaseModel):
    version: str = PLAN_VERSION
    session_id: str
    template_id: str
    template_version: str
    strategy: str
    target_duration_ms: int | None = None
    source_duration_ms: int
    lead_in_ms: int = 0
    tail_ms: int = 0
    body_output_ms: int = 0
    output_duration_ms: int = 0
    reachable: bool = True
    warnings: list[PlanWarning] = Field(default_factory=list)
    segments: list[SpeedSegment] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def resegment_output(self) -> None:
        cursor = max(0, self.lead_in_ms)
        for index, segment in enumerate(self.segments):
            segment.index = index
            duration = max(
                1,
                int(round(segment.source_duration_ms / max(segment.speed, 0.01))),
            )
            segment.output_start_ms = cursor
            segment.output_end_ms = cursor + duration
            cursor += duration
        self.body_output_ms = cursor - max(0, self.lead_in_ms)
        self.output_duration_ms = cursor + max(0, self.tail_ms)

    def source_to_output_ms(self, source_ms: int) -> int:
        if not self.segments:
            return max(0, source_ms)
        for segment in self.segments:
            if segment.source_start_ms <= source_ms < segment.source_end_ms:
                offset = (source_ms - segment.source_start_ms) / max(segment.speed, 0.01)
                return segment.output_start_ms + int(round(offset))
        last = self.segments[-1]
        if source_ms >= last.source_end_ms:
            return self.output_duration_ms
        return self.lead_in_ms

    def output_to_source_ms(self, output_ms: int) -> int:
        if not self.segments:
            return max(0, output_ms)
        for segment in self.segments:
            if segment.output_start_ms <= output_ms < segment.output_end_ms:
                offset = (output_ms - segment.output_start_ms) * segment.speed
                return segment.source_start_ms + int(round(offset))
        last = self.segments[-1]
        if output_ms >= last.output_end_ms:
            return last.source_end_ms
        return 0


@dataclass(frozen=True, slots=True)
class _Span:
    start_ms: int
    end_ms: int
    kind: str
    protected: bool
    protection_reason: str | None
    event_refs: tuple[str, ...]


def default_speed(kind: str, spec: SpeedSpec) -> float:
    profiles = spec.profiles
    return {
        RECRUIT_KEY: profiles.key_recruit,
        RECRUIT_NORMAL: profiles.recruit,
        RECRUIT_THINKING: profiles.thinking,
        IDLE: profiles.idle,
        COMBAT_NORMAL: profiles.combat,
        COMBAT_KEY: profiles.key_combat,
        COMBAT_RESULT: profiles.result,
        FINAL_COMBAT: profiles.final_combat,
        BODY: 1.0,
    }.get(kind, 1.0)


def speed_bounds(
    kind: str, spec: SpeedSpec, *, uniform: bool = False
) -> tuple[float, float]:
    if uniform:
        return 1.0, spec.max_speed
    low, high = TYPE_SPEED_BOUNDS.get(kind, (1.0, spec.max_speed))
    return low, min(high, spec.max_speed) if high > 1.0 else high


def _merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not ranges:
        return []
    ordered = sorted(ranges)
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        current_start, current_end = merged[-1]
        if start <= current_end:
            merged[-1] = (current_start, max(current_end, end))
        else:
            merged.append((start, end))
    return merged


def _combat_intervals(
    entries: list[TimelineEntry], duration_ms: int
) -> list[dict[str, Any]]:
    intervals: list[dict[str, Any]] = []
    pending: TimelineEntry | None = None
    for entry in entries:
        if entry.event_type == GameEventType.COMBAT_STARTED.value and pending is None:
            pending = entry
        elif entry.event_type == GameEventType.COMBAT_ENDED.value and pending is not None:
            start = pending.recording_ms
            end = max(start + 1, entry.recording_ms)
            intervals.append(
                {
                    "start": start,
                    "end": min(end, duration_ms),
                    "start_entry": pending,
                    "end_entry": entry,
                    "entries": [pending, entry],
                }
            )
            pending = None
    if pending is not None:
        end = next(
            (
                item.recording_ms
                for item in entries
                if item.event_type == GameEventType.GAME_ENDED.value
                and item.recording_ms >= pending.recording_ms
            ),
            duration_ms,
        )
        intervals.append(
            {
                "start": pending.recording_ms,
                "end": min(max(pending.recording_ms + 1, end), duration_ms),
                "start_entry": pending,
                "end_entry": None,
                "entries": [pending],
            }
        )

    last_starts = [
        item.recording_ms
        for item in entries
        if item.event_type in {GameEventType.GAME_ENDED.value, GameEventType.PLAYER_RESULT.value}
    ]
    final_threshold = max(last_starts) if last_starts else None
    for interval in intervals:
        contained = [
            item
            for item in entries
            if interval["start"] <= item.recording_ms <= interval["end"]
        ]
        key = any(
            item.event_type == GameEventType.HERO_DAMAGED.value
            and is_key_event(item.event_type, item.payload or {})
            for item in contained
        )
        is_final = (
            final_threshold is not None
            and interval["end"] <= final_threshold + 30000
            and interval is intervals[-1]
        )
        interval["kind"] = (
            FINAL_COMBAT if is_final else (COMBAT_KEY if key else COMBAT_NORMAL)
        )
        interval["protected"] = True
        interval["reason"] = (
            "final_combat" if is_final else ("key_combat" if key else "combat")
        )
        interval["refs"] = tuple(
            dict.fromkeys(
                [interval["start_entry"].event_id]
                + ([interval["end_entry"].event_id] if interval["end_entry"] else [])
                + [item.event_id for item in contained if item.is_key]
            )
        )
    return intervals


def _protect_entries(
    entries: list[TimelineEntry], spec: SpeedSpec, duration_ms: int
) -> list[_Span]:
    if not spec.protect_key_events:
        return []
    spans: list[_Span] = []
    for entry in entries:
        if entry.evidence_level == UNKNOWN_EVIDENCE:
            continue
        if entry.evidence_level == LOW_EVIDENCE:
            continue
        if entry.event_type not in PROTECTED_EVENT_TYPES:
            continue
        if entry.event_type == GameEventType.HERO_DAMAGED.value and not is_key_event(
            entry.event_type, entry.payload or {}
        ):
            continue
        start = max(0, entry.recording_ms - spec.context_before_ms)
        end = min(duration_ms, entry.recording_ms + spec.context_after_ms)
        if end <= start:
            continue
        spans.append(
            _Span(
                start_ms=start,
                end_ms=end,
                kind=RECRUIT_KEY,
                protected=True,
                protection_reason=f"key_event:{entry.event_type}",
                event_refs=(entry.event_id,),
            )
        )
    return spans


def _fill_gaps(
    start_ms: int, end_ms: int, spec: SpeedSpec
) -> list[_Span]:
    if end_ms <= start_ms:
        return []
    length = end_ms - start_ms
    if length >= spec.idle_after_ms:
        kind = IDLE
    elif length >= spec.thinking_after_ms:
        kind = RECRUIT_THINKING
    else:
        kind = RECRUIT_NORMAL
    return [
        _Span(
            start_ms=start_ms,
            end_ms=end_ms,
            kind=kind,
            protected=False,
            protection_reason=None,
            event_refs=(),
        )
    ]


def _subtract(
    start_ms: int, end_ms: int, blocked: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    """Return ``[start, end]`` minus the union of ``blocked`` ranges."""
    pieces = [(start_ms, end_ms)]
    for block_start, block_end in blocked:
        next_pieces: list[tuple[int, int]] = []
        for piece_start, piece_end in pieces:
            if block_end <= piece_start or block_start >= piece_end:
                next_pieces.append((piece_start, piece_end))
                continue
            if piece_start < block_start:
                next_pieces.append((piece_start, block_start))
            if block_end < piece_end:
                next_pieces.append((block_end, piece_end))
        pieces = next_pieces
    return pieces


def _merge_segments(segments: list[SpeedSegment]) -> list[SpeedSegment]:
    merged: list[SpeedSegment] = []
    for segment in segments:
        if (
            merged
            and merged[-1].segment_type == segment.segment_type
            and merged[-1].protected == segment.protected
            and abs(merged[-1].speed - segment.speed) < 0.001
            and merged[-1].source_end_ms == segment.source_start_ms
        ):
            previous = merged[-1]
            previous.source_end_ms = segment.source_end_ms
            previous.event_refs = list(
                dict.fromkeys(previous.event_refs + segment.event_refs)
            )[:12]
            continue
        merged.append(segment)
    return merged


def _cap_segments(segments: list[SpeedSegment]) -> list[SpeedSegment]:
    if len(segments) <= MAX_SEGMENTS:
        return segments
    working = list(segments)
    while len(working) > MAX_SEGMENTS:
        candidates = [i for i, segment in enumerate(working) if not segment.protected]
        if not candidates:
            break
        index = min(candidates, key=lambda i: working[i].source_duration_ms)
        if index + 1 < len(working):
            target, source = working[index + 1], working[index]
        elif index > 0:
            target, source = working[index - 1], working[index]
        else:
            break
        target.source_start_ms = min(target.source_start_ms, source.source_start_ms)
        target.source_end_ms = max(target.source_end_ms, source.source_end_ms)
        target.event_refs = list(
            dict.fromkeys(target.event_refs + source.event_refs)
        )[:12]
        working.remove(source)
    return working


def _output_ms(segments: list[SpeedSegment]) -> int:
    return sum(
        max(1, int(round(segment.source_duration_ms / max(segment.speed, 0.01))))
        for segment in segments
    )


def _solve_target(
    segments: list[SpeedSegment], spec: SpeedSpec, target_body_ms: int
) -> tuple[bool, list[PlanWarning]]:
    warnings: list[PlanWarning] = []
    natural = _output_ms(segments)
    if target_body_ms <= 0:
        return False, [
            PlanWarning(
                code=TARGET_BELOW_MINIMUM,
                detail={"target_ms": target_body_ms, "natural_ms": natural},
            )
        ]
    if natural <= target_body_ms:
        if natural < target_body_ms * 0.9:
            warnings.append(
                PlanWarning(
                    code=TARGET_ABOVE_NATURAL,
                    detail={"target_ms": target_body_ms, "natural_ms": natural},
                )
            )
        return True, warnings

    order = [IDLE, RECRUIT_THINKING, RECRUIT_NORMAL, COMBAT_RESULT]
    for kind in order:
        candidates = [
            index
            for index, segment in enumerate(segments)
            if segment.segment_type == kind and not segment.protected and not segment.locked
        ]
        if not candidates:
            continue
        low, high = speed_bounds(kind, spec)
        base = default_speed(kind, spec)
        for index in candidates:
            segments[index].speed = round(min(high, spec.max_speed), 2)
            segments[index].speed_reason = "target_adjusted"
        if _output_ms(segments) <= target_body_ms:
            lo, hi = min(base, high), max(base, high)
            for _ in range(40):
                mid = (lo + hi) / 2
                for index in candidates:
                    segments[index].speed = round(mid, 2)
                if _output_ms(segments) <= target_body_ms:
                    hi = mid
                else:
                    lo = mid
            for index in candidates:
                segments[index].speed = round(hi, 2)
            # Rounding up can overshoot; step down until the target is met.
            while (
                _output_ms(segments) > target_body_ms
                and segments[candidates[0]].speed > max(base, TYPE_SPEED_BOUNDS[kind][0])
            ):
                for index in candidates:
                    segments[index].speed = round(segments[index].speed - 0.01, 2)
            break

    minimum = _output_ms(segments)
    if minimum <= target_body_ms:
        return True, warnings
    warnings.append(
        PlanWarning(
            code=TARGET_UNREACHABLE,
            detail={
                "target_ms": target_body_ms,
                "estimated_ms": minimum,
                "shortfall_ms": minimum - target_body_ms,
                "protected_ms": sum(
                    max(
                        1,
                        int(round(segment.source_duration_ms / segment.speed)),
                    )
                    for segment in segments
                    if segment.protected
                ),
            },
        )
    )
    return False, warnings


def build_speed_plan(
    *,
    session_id: str,
    template_id: str,
    template_version: str,
    entries: list[TimelineEntry],
    source_duration_ms: int,
    spec: SpeedSpec,
    lead_in_ms: int = 0,
    tail_ms: int = 0,
    now: datetime | None = None,
) -> PlaybackPlan:
    duration = max(1, int(source_duration_ms))
    filtered = [
        entry for entry in entries if (entry.payload or {}).get("snapshot") is not True
    ]

    if spec.uniform.enabled:
        uniform_speed = round(spec.uniform.speed, 2)
        plan = PlaybackPlan(
            session_id=session_id,
            template_id=template_id,
            template_version=template_version,
            strategy=UNIFORM_SPEED,
            target_duration_ms=None,
            source_duration_ms=duration,
            lead_in_ms=max(0, lead_in_ms),
            tail_ms=max(0, tail_ms),
            reachable=True,
            generated_at=now or datetime.now(UTC),
            segments=[
                SpeedSegment(
                    source_start_ms=0,
                    source_end_ms=duration,
                    speed=uniform_speed,
                    segment_type=BODY,
                    protected=False,
                    speed_reason="uniform_template",
                )
            ],
        )
        plan.resegment_output()
        return plan

    if not spec.enabled:
        disabled_segments = [
            SpeedSegment(
                source_start_ms=0,
                source_end_ms=duration,
                speed=1.0,
                segment_type=BODY,
                protected=True,
                protection_reason="speed_disabled",
                speed_reason="disabled",
            )
        ]
        plan = PlaybackPlan(
            session_id=session_id,
            template_id=template_id,
            template_version=template_version,
            strategy=spec.strategy,
            target_duration_ms=spec.target_duration_ms,
            source_duration_ms=duration,
            lead_in_ms=max(0, lead_in_ms),
            tail_ms=max(0, tail_ms),
            reachable=True,
            generated_at=now or datetime.now(UTC),
            segments=disabled_segments,
        )
        plan.resegment_output()
        return plan

    combats = _combat_intervals(filtered, duration)
    protection_spans = _protect_entries(filtered, spec, duration)
    protected_ranges = _merge_ranges(
        [(item["start"], item["end"]) for item in combats]
        + [(item.start_ms, item.end_ms) for item in protection_spans]
    )

    spans: list[_Span] = []
    for combat in combats:
        spans.append(
            _Span(
                start_ms=combat["start"],
                end_ms=combat["end"],
                kind=combat["kind"],
                protected=True,
                protection_reason=combat["reason"],
                event_refs=combat["refs"],
            )
        )
        # Result window after the fight; can be compressed by the target solver.
        result_end = min(
            duration,
            combat["end"] + max(0, spec.result_hold_ms),
        )
        for piece_start, piece_end in _subtract(
            combat["end"], result_end, protected_ranges
        ):
            if piece_end - piece_start >= 1000:
                spans.append(
                    _Span(
                        start_ms=piece_start,
                        end_ms=piece_end,
                        kind=COMBAT_RESULT,
                        protected=False,
                        protection_reason=None,
                        event_refs=combat["refs"][:2],
                    )
                )
    for item in protection_spans:
        for piece_start, piece_end in _subtract(
            item.start_ms,
            item.end_ms,
            [(combat["start"], combat["end"]) for combat in combats],
        ):
            if piece_end > piece_start:
                spans.append(
                    _Span(
                        start_ms=piece_start,
                        end_ms=piece_end,
                        kind=RECRUIT_KEY,
                        protected=True,
                        protection_reason=item.protection_reason,
                        event_refs=item.event_refs,
                    )
                )

    spans.sort(key=lambda item: (item.start_ms, item.end_ms))
    covered = _merge_ranges([(item.start_ms, item.end_ms) for item in spans])
    for gap_start, gap_end in _subtract(0, duration, covered):
        spans.extend(_fill_gaps(gap_start, gap_end, spec))
    spans.sort(key=lambda item: (item.start_ms, item.end_ms))

    segments: list[SpeedSegment] = []
    for span in spans:
        if span.end_ms <= span.start_ms:
            continue
        if segments and span.start_ms < segments[-1].source_end_ms:
            span = _Span(
                start_ms=segments[-1].source_end_ms,
                end_ms=span.end_ms,
                kind=span.kind,
                protected=span.protected,
                protection_reason=span.protection_reason,
                event_refs=span.event_refs,
            )
            if span.end_ms <= span.start_ms:
                continue
        segments.append(
            SpeedSegment(
                source_start_ms=span.start_ms,
                source_end_ms=span.end_ms,
                speed=round(default_speed(span.kind, spec), 2),
                segment_type=span.kind,
                protected=span.protected,
                protection_reason=span.protection_reason,
                speed_reason=(
                    "combat_protected"
                    if span.protected and span.kind.startswith("COMBAT")
                    else ("key_event_protected" if span.protected else "default")
                ),
                event_refs=list(span.event_refs)[:12],
            )
        )

    segments = _cap_segments(_merge_segments(segments))
    warnings: list[PlanWarning] = []
    if len(segments) >= MAX_SEGMENTS:
        warnings.append(
            PlanWarning(code=SEGMENTS_MERGED, detail={"segments": len(segments)})
        )

    reachable = True
    if spec.strategy == "TARGET_DURATION" and spec.target_duration_ms:
        target_body = spec.target_duration_ms - max(0, lead_in_ms) - max(0, tail_ms)
        reachable, target_warnings = _solve_target(segments, spec, target_body)
        warnings.extend(target_warnings)

    plan = PlaybackPlan(
        session_id=session_id,
        template_id=template_id,
        template_version=template_version,
        strategy=spec.strategy,
        target_duration_ms=spec.target_duration_ms,
        source_duration_ms=duration,
        lead_in_ms=max(0, lead_in_ms),
        tail_ms=max(0, tail_ms),
        reachable=reachable,
        warnings=warnings,
        generated_at=now or datetime.now(UTC),
        segments=segments,
    )
    plan.resegment_output()
    return plan


def apply_manual_speeds(
    plan: PlaybackPlan, spec: SpeedSpec, edits: list[dict[str, Any]]
) -> PlaybackPlan:
    """Apply speed/lock edits to an existing plan and recompute output times."""
    if len(edits) != len(plan.segments):
        raise ValueError("segment count does not match the saved plan")
    updated: list[SpeedSegment] = []
    for index, (segment, edit) in enumerate(zip(plan.segments, edits, strict=True)):
        start = int(edit.get("source_start_ms", -1))
        end = int(edit.get("source_end_ms", -1))
        if start != segment.source_start_ms or end != segment.source_end_ms:
            raise ValueError(f"segment {index} boundaries cannot change")
        speed = float(edit.get("speed", segment.speed))
        new_locked = bool(edit.get("locked", segment.locked))
        low, high = speed_bounds(
            segment.segment_type,
            spec,
            uniform=plan.strategy == UNIFORM_SPEED,
        )
        if speed < low - 1e-6 or speed > high + 1e-6:
            raise ValueError(
                f"segment {index} speed {speed} outside {low}-{high} for {segment.segment_type}"
            )
        if segment.locked and new_locked and abs(speed - segment.speed) > 1e-6:
            raise ValueError(f"segment {index} is locked to original speed")
        updated.append(
            segment.model_copy(
                update={
                    "speed": round(speed, 2),
                    "locked": new_locked,
                    "speed_reason": (
                        "manual"
                        if abs(speed - segment.speed) > 1e-6
                        else segment.speed_reason
                    ),
                }
            )
        )

    result = plan.model_copy(deep=True)
    result.segments = updated
    result.resegment_output()
    result.warnings = [
        warning for warning in result.warnings if not warning.code.startswith("TARGET_")
    ]
    if plan.target_duration_ms:
        body_target = plan.target_duration_ms - plan.lead_in_ms - plan.tail_ms
        if result.body_output_ms > body_target:
            result.reachable = False
            result.warnings.append(
                PlanWarning(
                    code=TARGET_MANUAL_OVERSHOOT,
                    detail={
                        "target_ms": body_target,
                        "estimated_ms": result.body_output_ms,
                    },
                )
            )
    return result


def plan_config_hash(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]
