from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from app.analysis.timeline import TimelineEntry

CATEGORY_PRIORITY = ["COMBAT", "HERO_DAMAGE", "GAME_END", "PURCHASE_STREAK", "COMBO"]

# OBSERVED damage/reward facts are useful context but must not score like
# directly verified events. INFERRED/UNKNOWN events never contribute.
EVIDENCE_FACTOR = {"DIRECT": 1.0, "OBSERVED": 0.6, "INFERRED": 0.3, "UNKNOWN": 0.0}
CATEGORY_TITLES = {
    "COMBAT": "战斗高光",
    "HERO_DAMAGE": "英雄受创",
    "GAME_END": "对局结束",
    "PURCHASE_STREAK": "购买连击",
    "COMBO": "关键时刻",
}
EVENT_LABELS = {
    "COMBAT_STARTED": "战斗开始",
    "COMBAT_ENDED": "战斗结束",
    "HERO_DAMAGED": "英雄受创",
    "GAME_ENDED": "对局结束",
    "PLAYER_RESULT": "最终排名",
    "REWARD_CANDIDATES_SHOWN": "奖励候选出现",
    "COMBAT_DAMAGE_SUMMARY": "战斗伤害统计",
    "MINION_PURCHASED": "购买随从",
    "MINION_SOLD": "出售随从",
    "SHOP_REROLLED": "刷新商店",
    "HERO_IDENTIFIED": "识别英雄",
    "GAME_STARTED": "对局开始",
}


@dataclass(slots=True)
class SegmentCandidate:
    start_ms: int
    end_ms: int
    score: int
    category: str
    title: str
    reason: str
    event_ids: list[str] = field(default_factory=list)
    confidence: float = 0.6
    metadata: dict[str, Any] = field(default_factory=dict)


def _category(counts: Counter[str], score: int) -> str:
    if counts.get("COMBAT_STARTED") or counts.get("COMBAT_ENDED"):
        return "COMBAT"
    if counts.get("HERO_DAMAGED"):
        return "HERO_DAMAGE"
    if counts.get("GAME_ENDED") or counts.get("PLAYER_RESULT"):
        return "GAME_END"
    if counts.get("MINION_PURCHASED", 0) >= 2:
        return "PURCHASE_STREAK"
    return "COMBO"


def _reason(counts: Counter[str], turn: int | None) -> str:
    parts = [
        f"{label} × {counts[key]}"
        for key, label in EVENT_LABELS.items()
        if counts.get(key)
    ]
    prefix = f"第 {turn} 回合 · " if turn is not None else ""
    return prefix + "，".join(parts[:4])


def _turn_for(entries: list[TimelineEntry], anchor: TimelineEntry) -> int | None:
    best: int | None = None
    for entry in entries:
        value = entry.payload.get("turn")
        if (
            isinstance(value, int)
            and entry.recording_ms <= anchor.recording_ms
            and (best is None or value > best)
        ):
            best = value
    value = anchor.payload.get("turn")
    if isinstance(value, int):
        best = value if best is None else max(best, value)
    return best


def score_timeline(
    timeline: list[TimelineEntry], rules: dict[str, Any], duration_ms: int
) -> list[SegmentCandidate]:
    weights: dict[str, float] = {
        str(key): float(value) for key, value in dict(rules["weights"]).items()
    }
    options: dict[str, float] = {
        str(key): float(value) for key, value in dict(rules["options"]).items()
    }
    before = int(options["window_before_ms"])
    after = int(options["window_after_ms"])
    span = max(before, after)
    threshold = int(options["threshold"])
    min_duration = int(options["min_duration_ms"])
    max_duration = int(options["max_duration_ms"])
    merge_gap = int(options["merge_gap_ms"])
    max_segments = int(options["max_segments"])
    multiplier = options["score_multiplier"]
    bonus = options["consecutive_bonus"]
    close_window = int(options["consecutive_window_ms"])

    last_ms = max((entry.recording_ms for entry in timeline), default=0)
    effective_duration = duration_ms if duration_ms > 0 else max(last_ms + after, min_duration)
    anchors = [
        entry
        for entry in timeline
        if entry.is_key
        and weights.get(entry.event_type, 0.0) > 0
        and entry.verification_status in {"VERIFIED", "PARTIAL"}
        and entry.payload.get("snapshot") is not True
    ]
    candidates: list[SegmentCandidate] = []
    for anchor in anchors:
        anchor_ms = anchor.recording_ms
        total = 0.0
        counts: Counter[str] = Counter()
        event_ids: list[str] = []
        close = 0
        for entry in timeline:
            if entry.payload.get("snapshot") is True:
                continue
            weight = weights.get(entry.event_type, 0.0) * EVIDENCE_FACTOR.get(
                entry.evidence_level, 0.0
            )
            if weight <= 0:
                continue
            distance = abs(entry.recording_ms - anchor_ms)
            if distance > span:
                continue
            decay = max(0.4, 1.0 - distance / (2.0 * span))
            total += weight * decay
            counts[entry.event_type] += 1
            event_ids.append(entry.event_id)
            if distance <= close_window:
                close += 1
        if close >= 2:
            total *= bonus
        score = max(0, min(100, round(total * multiplier)))
        if score < threshold:
            continue
        start = max(0, anchor_ms - before)
        end = min(effective_duration, anchor_ms + after)
        if end - start < min_duration:
            end = min(effective_duration, start + min_duration)
            start = max(0, end - min_duration)
        if end - start > max_duration:
            end = start + max_duration
        if end <= start:
            continue
        category = _category(counts, score)
        candidates.append(
            SegmentCandidate(
                start_ms=start,
                end_ms=end,
                score=score,
                category=category,
                title=CATEGORY_TITLES[category],
                reason=_reason(counts, _turn_for(timeline, anchor)),
                event_ids=event_ids,
                confidence=round(min(0.95, 0.5 + score / 200.0), 2),
                metadata={"event_counts": dict(counts)},
            )
        )

    merged: list[SegmentCandidate] = []
    for candidate in sorted(candidates, key=lambda item: item.start_ms):
        if merged and candidate.start_ms <= merged[-1].end_ms + merge_gap:
            previous = merged[-1]
            previous.end_ms = min(
                effective_duration, max(previous.end_ms, candidate.end_ms)
            )
            previous.score = max(previous.score, candidate.score)
            previous.event_ids = list(
                dict.fromkeys(previous.event_ids + candidate.event_ids)
            )
            previous.metadata["event_counts"] = dict(
                Counter(previous.metadata.get("event_counts", {}))
                + Counter(candidate.metadata.get("event_counts", {}))
            )
            category = min(
                {previous.category, candidate.category},
                key=lambda value: CATEGORY_PRIORITY.index(value),
            )
            previous.category = category
            previous.title = CATEGORY_TITLES[category]
            previous.confidence = round(min(0.95, 0.5 + previous.score / 200.0), 2)
            continue
        merged.append(candidate)

    final: list[SegmentCandidate] = []
    for candidate in merged:
        if candidate.end_ms - candidate.start_ms < min_duration:
            candidate.end_ms = min(
                effective_duration, candidate.start_ms + min_duration
            )
            candidate.start_ms = max(0, candidate.end_ms - min_duration)
        if candidate.end_ms <= candidate.start_ms:
            continue
        final.append(candidate)
    final.sort(key=lambda item: item.score, reverse=True)
    final = final[:max_segments]
    final.sort(key=lambda item: item.start_ms)
    return final
