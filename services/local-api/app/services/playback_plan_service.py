"""Persisted speed-ramp plans for full-match rendering."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.detector import mark_timeline
from app.analysis.speed_plan import (
    PlanWarning,
    PlaybackPlan,
    SpeedSegment,
    apply_manual_speeds,
    build_speed_plan,
    plan_config_hash,
)
from app.analysis.timeline import build_timeline
from app.core.errors import NotFoundError, ValidationError
from app.models.game import GameEvent, GameSession, Recording
from app.models.video import VideoPlaybackPlan
from app.services.template_service import TemplateService
from app.video.style import ReplayTemplate


class PlaybackPlanService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        templates: TemplateService,
    ) -> None:
        self._session_factory = session_factory
        self._templates = templates

    # ------------------------------------------------------------------ inputs
    def _context(
        self, profile_id: str, session_id: str, template_id: str
    ) -> tuple[GameSession, Recording, list[GameEvent], ReplayTemplate]:
        with self._session_factory() as db:
            session = db.get(GameSession, session_id)
            if (
                session is None
                or session.profile_id != profile_id
                or session.deleted_at is not None
            ):
                raise NotFoundError(
                    "Game session not found", details={"session_id": session_id}
                )
            recording = db.scalars(
                select(Recording).where(Recording.session_id == session_id)
            ).first()
            if recording is None or not recording.duration_ms:
                raise ValidationError(
                    "Session has no recorded duration", code="NO_RECORDING"
                )
            events = list(
                db.scalars(
                    select(GameEvent)
                    .where(GameEvent.session_id == session_id)
                    .order_by(GameEvent.event_time, GameEvent.id)
                ).all()
            )
        template = self._templates.get(profile_id, template_id).template
        return session, recording, events, template

    @staticmethod
    def _lead_in_ms(template: ReplayTemplate) -> int:
        return template.opening.duration_ms if template.opening.enabled else 0

    @staticmethod
    def _tail_ms(template: ReplayTemplate) -> int:
        interaction = (
            template.interaction.duration_ms if template.interaction.enabled else 0
        )
        outro = template.outro.duration_ms if template.outro.mode != "none" else 0
        return interaction + outro

    def compute(
        self, profile_id: str, session_id: str, template_id: str
    ) -> tuple[PlaybackPlan, ReplayTemplate, Recording]:
        _session, recording, events, template = self._context(
            profile_id, session_id, template_id
        )
        timeline = mark_timeline(build_timeline(events, recording))
        plan = build_speed_plan(
            session_id=session_id,
            template_id=template.id,
            template_version=template.version,
            entries=timeline,
            source_duration_ms=int(recording.duration_ms or 0),
            spec=template.speed,
            lead_in_ms=self._lead_in_ms(template),
            tail_ms=self._tail_ms(template),
        )
        return plan, template, recording

    # --------------------------------------------------------------- persistence
    @staticmethod
    def config_hash(template: ReplayTemplate) -> str:
        return plan_config_hash(template.speed.model_dump(mode="json"))

    def generate(
        self, profile_id: str, session_id: str, template_id: str
    ) -> tuple[PlaybackPlan, bool]:
        plan, template, _recording = self.compute(profile_id, session_id, template_id)
        payload_hash = self.config_hash(template)
        with self._session_factory() as db:
            row = db.scalars(
                select(VideoPlaybackPlan).where(
                    VideoPlaybackPlan.session_id == session_id,
                    VideoPlaybackPlan.template_id == template.id,
                )
            ).first()
            if row is None:
                row = VideoPlaybackPlan(
                    profile_id=profile_id,
                    session_id=session_id,
                    template_id=template.id,
                    template_version=template.version,
                    config_hash=payload_hash,
                    strategy=plan.strategy,
                    target_duration_ms=plan.target_duration_ms,
                    source_duration_ms=plan.source_duration_ms,
                    output_duration_ms=plan.output_duration_ms,
                    reachable=plan.reachable,
                    segments_json=[item.model_dump(mode="json") for item in plan.segments],
                    warnings_json=[
                        warning.model_dump(mode="json") for warning in plan.warnings
                    ],
                )
                db.add(row)
            else:
                self._apply_row(
                    row, plan, template, payload_hash, edited=False
                )
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                raise ValidationError(
                    "播放规划保存冲突，请重试", code="PLAYBACK_PLAN_CONFLICT"
                ) from None
        return plan, False

    def get(
        self, profile_id: str, session_id: str, template_id: str
    ) -> tuple[PlaybackPlan, bool]:
        with self._session_factory() as db:
            row = db.scalars(
                select(VideoPlaybackPlan).where(
                    VideoPlaybackPlan.session_id == session_id,
                    VideoPlaybackPlan.template_id == template_id,
                )
            ).first()
            if row is None or row.profile_id != profile_id:
                raise NotFoundError(
                    "Playback plan not found",
                    code="PLAYBACK_PLAN_NOT_FOUND",
                    details={"session_id": session_id, "template_id": template_id},
                )
            db.expunge(row)
        plan = self._from_row(row)
        template = self._templates.get(profile_id, template_id).template
        stale = (
            row.template_version != template.version
            or row.config_hash != self.config_hash(template)
        )
        return plan, stale

    def save_manual(
        self,
        profile_id: str,
        session_id: str,
        template_id: str,
        edits: list[dict[str, Any]],
    ) -> tuple[PlaybackPlan, bool]:
        plan, _stale = self.get(profile_id, session_id, template_id)
        template = self._templates.get(profile_id, template_id).template
        try:
            updated = apply_manual_speeds(plan, template.speed, edits)
        except ValueError as exc:
            raise ValidationError(str(exc), code="PLAYBACK_SEGMENT_INVALID") from exc
        payload_hash = self.config_hash(template)
        with self._session_factory() as db:
            row = db.scalars(
                select(VideoPlaybackPlan).where(
                    VideoPlaybackPlan.session_id == session_id,
                    VideoPlaybackPlan.template_id == template.id,
                )
            ).first()
            if row is None:
                raise NotFoundError(
                    "Playback plan not found", code="PLAYBACK_PLAN_NOT_FOUND"
                )
            self._apply_row(row, updated, template, payload_hash, edited=True)
            db.commit()
        return updated, False

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _apply_row(
        row: VideoPlaybackPlan,
        plan: PlaybackPlan,
        template: ReplayTemplate,
        payload_hash: str,
        *,
        edited: bool,
    ) -> None:
        row.template_version = template.version
        row.config_hash = payload_hash
        row.strategy = plan.strategy
        row.target_duration_ms = plan.target_duration_ms
        row.source_duration_ms = plan.source_duration_ms
        row.output_duration_ms = plan.output_duration_ms
        row.reachable = plan.reachable
        row.segments_json = [item.model_dump(mode="json") for item in plan.segments]
        row.warnings_json = [
            warning.model_dump(mode="json") for warning in plan.warnings
        ]
        if edited:
            row.edited_at = datetime.now(UTC)

    @staticmethod
    def _from_row(row: VideoPlaybackPlan) -> PlaybackPlan:
        segments = [SpeedSegment.model_validate(item) for item in row.segments_json]
        warnings = [PlanWarning.model_validate(item) for item in row.warnings_json]
        lead_in = segments[0].output_start_ms if segments else 0
        tail = max(
            0,
            row.output_duration_ms - (segments[-1].output_end_ms if segments else 0),
        )
        return PlaybackPlan(
            session_id=row.session_id,
            template_id=row.template_id,
            template_version=row.template_version,
            strategy=row.strategy,
            target_duration_ms=row.target_duration_ms,
            source_duration_ms=row.source_duration_ms,
            lead_in_ms=lead_in,
            tail_ms=tail,
            body_output_ms=max(0, row.output_duration_ms - lead_in - tail),
            output_duration_ms=row.output_duration_ms,
            reachable=row.reachable,
            warnings=warnings,
            segments=segments,
            generated_at=row.created_at,
        )
