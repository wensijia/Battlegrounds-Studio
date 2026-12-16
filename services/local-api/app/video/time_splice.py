"""Time-range splicing: keep marked ranges and accelerate or remove the gaps."""

from __future__ import annotations

from app.analysis.speed_plan import PlaybackPlan, SpeedSegment
from app.core.errors import ValidationError
from app.video.style import ReplayTemplate, TimeSpliceSelection, TimeSpliceSpec

TIME_SPLICE_STRATEGY = "TIME_SPLICE"
TIME_SPLICE_KEEP = "TIME_SPLICE_KEEP"
TIME_SPLICE_GAP = "TIME_SPLICE_GAP"


def _lead_in_ms(template: ReplayTemplate) -> int:
    return template.opening.duration_ms if template.opening.enabled else 0


def _tail_ms(template: ReplayTemplate) -> int:
    interaction = template.interaction.duration_ms if template.interaction.enabled else 0
    outro = template.outro.duration_ms if template.outro.active else 0
    return interaction + outro


def _normalized_ranges(
    selection: TimeSpliceSelection, *, source_duration_ms: int, max_segments: int
) -> list[tuple[int, int]]:
    ordered = sorted((item.start_ms, item.end_ms) for item in selection.ranges)
    merged: list[tuple[int, int]] = []
    for start, end in ordered:
        if start < 0 or end > source_duration_ms or end <= start:
            raise ValidationError(
                f"时间段 {start}–{end}ms 超出录像范围 0–{source_duration_ms}ms",
                code="TIME_SPLICE_RANGE_INVALID",
            )
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    if not merged:
        raise ValidationError("至少需要标记一个时间段", code="TIME_SPLICE_RANGES_EMPTY")
    if len(merged) > max_segments:
        raise ValidationError(
            f"最多可标记 {max_segments} 个不重叠的时间段",
            code="TIME_SPLICE_TOO_MANY_RANGES",
        )
    return merged


def _gap_bounds(ranges: list[tuple[int, int]], *, source_duration_ms: int) -> list[tuple[int, int]]:
    bounds: list[tuple[int, int]] = []
    cursor = 0
    for start, end in ranges:
        if start > cursor:
            bounds.append((cursor, start))
        cursor = end
    if cursor < source_duration_ms:
        bounds.append((cursor, source_duration_ms))
    return bounds


def _resolved_gaps(
    *,
    selection: TimeSpliceSelection,
    spec: TimeSpliceSpec,
    bounds: list[tuple[int, int]],
) -> list[tuple[int, int, str, float]]:
    legacy_mode = selection.gap_mode or spec.default_gap_mode
    legacy_speed = selection.gap_speed or spec.default_gap_speed
    if selection.gaps is None:
        return [(start, end, legacy_mode, legacy_speed) for start, end in bounds]

    provided_bounds = [(gap.start_ms, gap.end_ms) for gap in selection.gaps]
    if provided_bounds != bounds:
        raise ValidationError(
            "间隙设置必须与保留时间段划定的全部未标记间隙逐一对齐",
            code="TIME_SPLICE_GAP_INVALID",
        )
    resolved: list[tuple[int, int, str, float]] = []
    for gap in selection.gaps:
        speed = gap.speed if gap.speed is not None else legacy_speed
        if gap.mode == "FAST_FORWARD" and (speed < 1.1 or speed > 8.0):
            raise ValidationError(
                "快进倍速必须在 1.1x 到 8.0x 之间",
                code="TIME_SPLICE_SPEED_INVALID",
            )
        resolved.append((gap.start_ms, gap.end_ms, gap.mode, speed))
    return resolved


def build_time_splice_plan(
    *,
    session_id: str,
    template: ReplayTemplate,
    selection: TimeSpliceSelection,
    source_duration_ms: int,
) -> PlaybackPlan:
    """Build the persisted body plan for a marked-range render.

    Selected ranges stay at 1.0x. Every unmarked gap (before the first range,
    between ranges and after the last range) is either accelerated to its own
    chosen speed or omitted from the body entirely. When ``selection.gaps`` is
    omitted, all gaps use the legacy selection/template fallback. Opening,
    interaction and outro template segments remain intact via lead-in/tail
    values.
    """

    if not template.time_splice.enabled:
        raise ValidationError(
            "当前模板未启用时间段内容拼接",
            code="TIME_SPLICE_DISABLED",
        )
    if source_duration_ms <= 0:
        raise ValidationError("录像时长不可用，无法规划时间段", code="NO_RECORDING_DURATION")
    spec = template.time_splice
    ranges = _normalized_ranges(
        selection, source_duration_ms=source_duration_ms, max_segments=spec.max_segments
    )
    gap_bounds = _gap_bounds(ranges, source_duration_ms=source_duration_ms)
    resolved_gaps = _resolved_gaps(selection=selection, spec=spec, bounds=gap_bounds)
    gap_iter = iter(resolved_gaps)

    segments: list[SpeedSegment] = []
    for start, end in ranges:
        cursor = segments[-1].source_end_ms if segments else 0
        if start > cursor:
            gap_start, gap_end, mode, speed = next(gap_iter)
            if mode == "FAST_FORWARD":
                segments.append(
                    SpeedSegment(
                        source_start_ms=gap_start,
                        source_end_ms=gap_end,
                        speed=speed,
                        segment_type=TIME_SPLICE_GAP,
                        speed_reason="time_splice_fast_forward",
                    )
                )
        segments.append(
            SpeedSegment(
                source_start_ms=start,
                source_end_ms=end,
                speed=1.0,
                segment_type=TIME_SPLICE_KEEP,
                speed_reason="time_splice_keep",
            )
        )
    tail_start, tail_end, tail_mode, tail_speed = next(gap_iter, (0, 0, "REMOVE", 1.0))
    if tail_end > tail_start and tail_mode == "FAST_FORWARD":
        segments.append(
            SpeedSegment(
                source_start_ms=tail_start,
                source_end_ms=tail_end,
                speed=tail_speed,
                segment_type=TIME_SPLICE_GAP,
                speed_reason="time_splice_fast_forward",
            )
        )
    if next(gap_iter, None) is not None:
        raise ValidationError(
            "间隙设置与保留时间段不匹配",
            code="TIME_SPLICE_GAP_INVALID",
        )
    if not any(item.segment_type == TIME_SPLICE_KEEP for item in segments):
        raise ValidationError("时间段拼接结果为空", code="TIME_SPLICE_EMPTY_RESULT")
    plan = PlaybackPlan(
        session_id=session_id,
        template_id=template.id,
        template_version=template.version,
        strategy=TIME_SPLICE_STRATEGY,
        source_duration_ms=source_duration_ms,
        lead_in_ms=_lead_in_ms(template),
        tail_ms=_tail_ms(template),
        segments=segments,
    )
    plan.resegment_output()
    return plan
