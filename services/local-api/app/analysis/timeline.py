from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.models.game import GameEvent, Recording


@dataclass(frozen=True, slots=True)
class TimelineEntry:
    event_id: str
    event_type: str
    event_time: datetime
    recording_ms: int
    confidence: float
    evidence_level: str
    verification_status: str
    is_key: bool
    payload: dict[str, object]


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def build_timeline(
    events: list[GameEvent], recording: Recording | None
) -> list[TimelineEntry]:
    """Map persisted log events onto the recording clock.

    The recording start is the authoritative anchor. Existing ``video_time_ms``
    is only a fallback for sessions recorded before the anchor was persisted.
    Nothing assumes that the game log and the recorder share a clock.
    """
    duration = recording.duration_ms if recording and recording.duration_ms else None
    started_at = _aware(recording.started_at) if recording and recording.started_at else None
    entries: list[TimelineEntry] = []
    for event in events:
        event_time = _aware(event.event_time)
        if started_at is not None and event_time < started_at - timedelta(seconds=10):
            # Events before the delayed recording boundary (hero selection and
            # early setup) have no picture. Keep only the boundary event itself.
            continue
        offset: float
        if started_at is not None:
            offset = (event_time - started_at).total_seconds() * 1000.0
        elif event.video_time_ms is not None:
            offset = float(event.video_time_ms)
        else:
            offset = 0.0
        offset = max(0.0, offset)
        if duration:
            offset = min(offset, float(duration))
        entries.append(
            TimelineEntry(
                event_id=event.id,
                event_type=event.event_type,
                event_time=event_time,
                recording_ms=int(round(offset)),
                confidence=event.confidence,
                evidence_level=event.evidence_level,
                verification_status=event.verification_status,
                is_key=event.is_key,
                payload=dict(event.payload_json or {}),
            )
        )
    entries.sort(key=lambda item: (item.recording_ms, item.event_time, item.event_id))
    return entries


def recording_duration_ms(recording: Recording | None) -> int:
    if recording is None or not recording.duration_ms:
        return 0
    return max(0, int(recording.duration_ms))
