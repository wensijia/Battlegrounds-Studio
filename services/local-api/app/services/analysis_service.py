from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.parser import PowerLogParser
from app.analysis.detector import mark_timeline
from app.analysis.rules import merge_rules
from app.analysis.scoring import SegmentCandidate, score_timeline
from app.analysis.timeline import TimelineEntry, build_timeline, recording_duration_ms
from app.core.config import Settings
from app.core.errors import NotFoundError, ValidationError
from app.core.paths import StorageLayout
from app.domain.enums import AnalysisStatus, HighlightStatus
from app.models.analysis import AnalysisRun
from app.models.base import utcnow
from app.models.game import GameEvent, GameSession, Recording
from app.models.system import SystemConfig
from app.models.video import Highlight
from app.services.session_service import SessionService

RULES_KEY = "analysis.scoring_rules"


def _event_digest(events: list[GameEvent]) -> str:
    payload = "|".join(event.id for event in events)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def _dedupe_key(entry: TimelineEntry) -> str:
    body = json.dumps(entry.payload, sort_keys=True, default=str)
    return hashlib.sha256(
        f"{entry.event_type}|{entry.event_time.isoformat()}|{body}".encode()
    ).hexdigest()[:40]


class AnalysisService:
    def __init__(
        self,
        settings: Settings,
        layout: StorageLayout,
        session_factory: sessionmaker[Session],
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._session_factory = session_factory
        self._sessions = SessionService(session_factory)

    def analyze_session(
        self,
        session_id: str,
        trigger: str = "MANUAL",
        force: bool = False,
        profile_id: str | None = None,
    ) -> AnalysisRun:
        with self._session_factory() as db:
            game = db.get(GameSession, session_id)
            if (
                game is None
                or game.deleted_at is not None
                or (profile_id is not None and game.profile_id != profile_id)
            ):
                raise NotFoundError(
                    "Game session not found", details={"session_id": session_id}
                )
            events = list(
                db.scalars(
                    select(GameEvent)
                    .where(GameEvent.session_id == session_id)
                    .order_by(GameEvent.event_time, GameEvent.id)
                ).all()
            )
            if not events:
                raise ValidationError(
                    "No parsed events are stored for this session",
                    code="NO_EVENTS",
                    details={"session_id": session_id},
                )
            trigger_kind = trigger.upper()
            digest = _event_digest(events)
            key = f"analyze:{session_id}:{trigger_kind}:{digest}"
            if force:
                key = f"{key}:{uuid4().hex[:8]}"
            existing = db.scalars(
                select(AnalysisRun).where(AnalysisRun.idempotency_key == key)
            ).first()
            if existing is not None and existing.status == AnalysisStatus.COMPLETED.value:
                return existing
            run = AnalysisRun(
                profile_id=game.profile_id,
                session_id=session_id,
                status=AnalysisStatus.RUNNING.value,
                trigger_kind=trigger_kind,
                parser_version=PowerLogParser.version,
                idempotency_key=key,
                started_at=utcnow(),
            )
            db.add(run)
            game.analysis_status = AnalysisStatus.RUNNING.value
            db.commit()
            run_id = run.id

        try:
            return self._run(run_id, session_id, trigger_kind)
        except Exception as exc:
            with self._session_factory() as db:
                failed = db.get(AnalysisRun, run_id)
                if failed is not None:
                    failed.status = AnalysisStatus.FAILED.value
                    failed.completed_at = utcnow()
                    failed.error_code = "ANALYSIS_FAILED"
                    failed.error_message = str(exc)[:2000]
                game = db.get(GameSession, session_id)
                if game is not None:
                    game.analysis_status = AnalysisStatus.FAILED.value
                db.commit()
            raise

    def _run(self, run_id: str, session_id: str, trigger: str) -> AnalysisRun:
        with self._session_factory() as db:
            run = db.get(AnalysisRun, run_id)
            game = db.get(GameSession, session_id)
            if run is None or game is None:
                raise NotFoundError("Analysis run not found", details={"run_id": run_id})
            recording = db.scalars(
                select(Recording).where(Recording.session_id == session_id)
            ).first()
            events = list(
                db.scalars(
                    select(GameEvent)
                    .where(GameEvent.session_id == session_id)
                    .order_by(GameEvent.event_time, GameEvent.id)
                ).all()
            )
            rules = self._load_rules(db)
            timeline = mark_timeline(build_timeline(events, recording))
            timeline = self._dedupe_timeline(timeline)
            duration = recording_duration_ms(recording)
            segments = score_timeline(timeline, rules, duration)

            entry_by_id = {entry.event_id: entry for entry in timeline}
            for event in events:
                entry = entry_by_id.get(event.id)
                if entry is None:
                    continue
                event.recording_time_ms = entry.recording_ms
                event.is_key = entry.is_key
                if not event.dedupe_key:
                    event.dedupe_key = _dedupe_key(entry)
                event.run_id = run.id

            db.query(Highlight).filter(
                Highlight.session_id == session_id,
                Highlight.status.in_(
                    [HighlightStatus.PROPOSED.value, HighlightStatus.REJECTED.value]
                ),
            ).delete(synchronize_session=False)

            for candidate in segments:
                db.add(self._highlight(game, candidate))

            top_score = max((candidate.score for candidate in segments), default=0)
            game.analysis_status = AnalysisStatus.COMPLETED.value
            game.highlight_score = float(top_score)
            summary = dict(game.summary_json or {})
            summary["analysis"] = {
                "run_id": run.id,
                "segments": len(segments),
                "events": len(timeline),
                "key_events": sum(1 for entry in timeline if entry.is_key),
                "top_score": top_score,
                "generated_at": datetime.now(UTC).isoformat(),
            }
            game.summary_json = summary

            run.status = AnalysisStatus.COMPLETED.value
            run.completed_at = utcnow()
            run.stats_json = {
                "events": len(timeline),
                "key_events": sum(1 for entry in timeline if entry.is_key),
                "segments": len(segments),
                "recording_ms": duration,
                "trigger": trigger,
                "event_counts": dict(Counter(event.event_type for event in events)),
            }
            db.commit()
            db.refresh(run)
            return run

    def _highlight(self, game: GameSession, candidate: SegmentCandidate) -> Highlight:
        return Highlight(
            session_id=game.id,
            profile_id=game.profile_id,
            start_ms=candidate.start_ms,
            end_ms=candidate.end_ms,
            score=float(candidate.score),
            category=candidate.category,
            highlight_type=candidate.category,
            title=candidate.title,
            explanation=candidate.reason,
            reason=candidate.reason,
            status=HighlightStatus.PROPOSED.value,
            event_ids_json=list(candidate.event_ids),
            confidence=candidate.confidence,
            selected=True,
            metadata_json=dict(candidate.metadata),
        )

    def _load_rules(self, db: Session) -> dict[str, object]:
        row = db.scalars(
            select(SystemConfig).where(
                SystemConfig.scope == "global", SystemConfig.config_key == RULES_KEY
            )
        ).first()
        value = row.value_json if row is not None else None
        return merge_rules(value if isinstance(value, dict) else None)

    @staticmethod
    def _dedupe_timeline(timeline: list[TimelineEntry]) -> list[TimelineEntry]:
        seen: set[tuple[str, int, str]] = set()
        result: list[TimelineEntry] = []
        for entry in timeline:
            marker = (
                entry.event_type,
                entry.recording_ms,
                json.dumps(entry.payload, sort_keys=True, default=str),
            )
            if marker in seen:
                continue
            seen.add(marker)
            result.append(entry)
        return result

    def get_event(self, profile_id: str, event_id: str) -> GameEvent:
        with self._session_factory() as db:
            event = db.get(GameEvent, event_id)
            if event is None:
                raise NotFoundError("Event not found", details={"event_id": event_id})
            game = db.get(GameSession, event.session_id)
            if game is None or game.profile_id != profile_id or game.deleted_at is not None:
                raise NotFoundError("Event not found", details={"event_id": event_id})
            return event

    def list_timeline(self, profile_id: str, session_id: str) -> list[GameEvent]:
        self._sessions.get_session(profile_id, session_id)
        with self._session_factory() as db:
            return list(
                db.scalars(
                    select(GameEvent)
                    .where(GameEvent.session_id == session_id)
                    .order_by(GameEvent.recording_time_ms, GameEvent.event_time, GameEvent.id)
                ).all()
            )

    def latest_run(self, profile_id: str, session_id: str) -> AnalysisRun | None:
        self._sessions.get_session(profile_id, session_id)
        with self._session_factory() as db:
            return db.scalars(
                select(AnalysisRun)
                .where(AnalysisRun.session_id == session_id)
                .order_by(AnalysisRun.created_at.desc())
            ).first()

    def get_run(self, profile_id: str, run_id: str) -> AnalysisRun:
        with self._session_factory() as db:
            run = db.get(AnalysisRun, run_id)
            if run is None or run.profile_id != profile_id:
                raise NotFoundError("Analysis run not found", details={"run_id": run_id})
            return run

    def list_highlights(self, profile_id: str, session_id: str) -> list[Highlight]:
        self._sessions.get_session(profile_id, session_id)
        with self._session_factory() as db:
            return list(
                db.scalars(
                    select(Highlight)
                    .where(Highlight.session_id == session_id)
                    .order_by(Highlight.start_ms)
                ).all()
            )

    def update_highlight(
        self,
        profile_id: str,
        highlight_id: str,
        start_ms: int | None,
        end_ms: int | None,
        status: str | None,
    ) -> Highlight:
        with self._session_factory() as db:
            row = db.get(Highlight, highlight_id)
            if row is None or row.profile_id != profile_id:
                raise NotFoundError(
                    "Highlight not found", details={"highlight_id": highlight_id}
                )
            recording = db.scalars(
                select(Recording).where(Recording.session_id == row.session_id)
            ).first()
            duration = recording_duration_ms(recording)
            new_start = row.start_ms if start_ms is None else start_ms
            new_end = row.end_ms if end_ms is None else end_ms
            if new_start < 0 or new_end <= new_start:
                raise ValidationError("Highlight range is invalid", code="INVALID_RANGE")
            if duration and new_end > duration:
                new_end = duration
            if duration and new_start >= duration:
                raise ValidationError(
                    "Highlight start is outside the recording", code="RANGE_OUTSIDE_RECORDING"
                )
            if status is not None and status not in {item.value for item in HighlightStatus}:
                raise ValidationError("Unknown highlight status", code="INVALID_STATUS")
            row.start_ms = new_start
            row.end_ms = new_end
            if status is not None:
                row.status = status
            row.edited_at = utcnow()
            db.commit()
            db.refresh(row)
            return row

    def rules(self) -> dict[str, object]:
        with self._session_factory() as db:
            return self._load_rules(db)
