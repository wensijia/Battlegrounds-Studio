from __future__ import annotations

from app.analysis.timeline import TimelineEntry
from app.domain.enums import GameEventType

KEY_EVENT_TYPES = {
    GameEventType.GAME_STARTED.value,
    GameEventType.COMBAT_STARTED.value,
    GameEventType.COMBAT_ENDED.value,
    GameEventType.HERO_DAMAGED.value,
    GameEventType.MINION_PURCHASED.value,
    GameEventType.GAME_ENDED.value,
    GameEventType.PLAYER_RESULT.value,
    GameEventType.TRIPLE_CREATED.value,
}


def is_key_event(event_type: str, payload: dict[str, object]) -> bool:
    if payload.get("snapshot") is True:
        return False
    if event_type in KEY_EVENT_TYPES:
        if event_type == GameEventType.HERO_DAMAGED.value:
            delta = payload.get("delta")
            return isinstance(delta, int) and delta >= 5
        return True
    return False


def mark_timeline(timeline: list[TimelineEntry]) -> list[TimelineEntry]:
    """Return timeline entries with detector verdicts applied."""
    marked: list[TimelineEntry] = []
    for entry in timeline:
        marked.append(
            TimelineEntry(
                event_id=entry.event_id,
                event_type=entry.event_type,
                event_time=entry.event_time,
                recording_ms=entry.recording_ms,
                confidence=entry.confidence,
                evidence_level=entry.evidence_level,
                verification_status=entry.verification_status,
                is_key=is_key_event(entry.event_type, entry.payload),
                payload=entry.payload,
            )
        )
    return marked
