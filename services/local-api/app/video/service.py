from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.speed_plan import PlaybackPlan, plan_config_hash
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.core.paths import StorageLayout
from app.domain.enums import (
    RenderOrientation,
    TaskStatus,
    VideoTaskType,
)
from app.models.base import utcnow
from app.models.game import GameEvent, GameSession, Recording
from app.models.profile import UserProfile
from app.models.video import Highlight, VideoAsset, VideoTask
from app.services.playback_plan_service import PlaybackPlanService
from app.services.template_service import TemplateService
from app.video.cover import render_cover
from app.video.encoder import EncoderSelector
from app.video.ffmpeg import ProgressCallback, RenderCancelled, render
from app.video.qc import QualityCheckError, quality_report
from app.video.replay import (
    ReplayPlan,
    build_replay_plan,
    prepare_replay_assets,
    render_replay,
)
from app.video.style import (
    AUDIO_SUFFIXES,
    FULL_REPLAY_TEMPLATE_ID,
    LEGACY_FULL_TEMPLATE_ID,
    ReplayTemplate,
    TimeSpliceSelection,
    resolve_media_path,
)
from app.video.subtitles import write_ass
from app.video.templates import build_timeline, cover_meta
from app.video.time_splice import build_time_splice_plan
from app.video.timeline import ClipSpec, SourceSpec, TimelineDocument

logger = get_logger(__name__)

ACTIVE_STATUSES = {TaskStatus.QUEUED.value, TaskStatus.RUNNING.value}


def _idempotency_key(
    session_id: str,
    task_type: VideoTaskType,
    orientation: RenderOrientation,
    highlight_id: str | None,
    template_id: str,
    plan_hash: str | None = None,
    bgm_hash: str | None = None,
    template_hash: str | None = None,
) -> str:
    key = (
        f"render:{session_id}:{task_type.value}:{orientation.value}:"
        f"{highlight_id or 'auto'}:{template_id}"
    )
    if template_hash:
        key += f":tpl{template_hash[:12]}"
    if plan_hash:
        key += f":{plan_hash[:12]}"
    if bgm_hash:
        key += f":bgm{bgm_hash[:12]}"
    return key


def _validate_bgm_paths(
    bgm_paths: list[str], task_type: VideoTaskType
) -> list[str]:
    if not bgm_paths:
        return []
    if task_type != VideoTaskType.FULL_MATCH:
        raise ValidationError(
            "BGM selection is only supported for full-match rendering",
            code="BGM_NOT_SUPPORTED",
        )
    resolved: list[str] = []
    for raw in bgm_paths:
        try:
            resolved.append(str(resolve_media_path(raw, AUDIO_SUFFIXES)))
        except ValueError as exc:
            raise ValidationError(str(exc), code="AUDIO_TRACK_MISSING") from exc
    return resolved


def _with_bgm_paths(template: ReplayTemplate, bgm_paths: list[str]) -> ReplayTemplate:
    """Apply render-time BGM choices to a copy of the template."""
    if not bgm_paths:
        return template
    bgm_tracks = [track for track in template.audio.tracks if track.kind == "bgm"]
    if len(bgm_paths) > len(bgm_tracks):
        raise ValidationError(
            "Template does not define enough BGM tracks", code="BGM_TRACKS_MISSING"
        )
    selected = {
        track.id: path for track, path in zip(bgm_tracks, bgm_paths, strict=False)
    }
    tracks = []
    for track in template.audio.tracks:
        if track.id in selected:
            tracks.append(
                track.model_copy(
                    update={"enabled": True, "path": selected[track.id]}
                )
            )
        elif track.kind == "bgm":
            tracks.append(track.model_copy(update={"enabled": False, "path": None}))
        else:
            tracks.append(track)
    return template.model_copy(
        update={"audio": template.audio.model_copy(update={"tracks": tracks})}
    )


def _safe_name(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in value)[:80]


def _qc_failure_message(report: dict[str, Any]) -> str:
    """Explain which quality checks failed and by how much."""
    failed = [
        f"{check['name']} ({check['detail']})"
        for check in report["checks"]
        if not check["ok"] and not check["warn_only"]
    ]
    return "QC failed: " + ", ".join(failed)


class VideoService:
    def __init__(
        self,
        settings: Settings,
        layout: StorageLayout,
        session_factory: sessionmaker[Session],
        templates: TemplateService,
        plans: PlaybackPlanService,
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._session_factory = session_factory
        self._templates = templates
        self._plans = plans
        self._encoders = EncoderSelector()
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._cancelled: set[str] = set()
        self._active: set[str] = set()
        self._stopping = False

    # --------------------------------------------------------------- queries
    def get_task(self, profile_id: str, task_id: str) -> VideoTask:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None or task.profile_id != profile_id:
                raise NotFoundError("Video task not found", details={"task_id": task_id})
            db.expunge(task)
            return task

    def list_tasks(
        self, profile_id: str, session_id: str | None = None, limit: int = 50
    ) -> list[VideoTask]:
        with self._session_factory() as db:
            query = select(VideoTask).where(VideoTask.profile_id == profile_id)
            if session_id:
                query = query.where(VideoTask.session_id == session_id)
            rows = list(
                db.scalars(query.order_by(VideoTask.created_at.desc()).limit(limit)).all()
            )
            for row in rows:
                db.expunge(row)
            return rows

    def list_assets(
        self, profile_id: str, session_id: str | None = None, limit: int = 100
    ) -> list[VideoAsset]:
        with self._session_factory() as db:
            query = select(VideoAsset).where(VideoAsset.profile_id == profile_id)
            if session_id:
                query = query.where(VideoAsset.session_id == session_id)
            rows = list(
                db.scalars(
                    query.order_by(VideoAsset.created_at.desc()).limit(limit)
                ).all()
            )
            for row in rows:
                db.expunge(row)
            return rows

    def get_asset(self, profile_id: str, asset_id: str) -> VideoAsset:
        with self._session_factory() as db:
            asset = db.get(VideoAsset, asset_id)
            if asset is None or asset.profile_id != profile_id:
                raise NotFoundError("Video asset not found", details={"asset_id": asset_id})
            db.expunge(asset)
            return asset

    # --------------------------------------------------------------- actions
    def delete_asset(
        self, profile_id: str, asset_id: str, delete_files: bool = False
    ) -> tuple[int, list[str]]:
        """Delete a rendered asset, optionally removing its generated files.

        Only files inside the managed output folders (``videos`` and ``covers``)
        are ever removed; anything else is reported instead of being touched.
        """

        deleted = 0
        errors: list[str] = []
        with self._session_factory() as db:
            asset = db.get(VideoAsset, asset_id)
            if asset is None or asset.profile_id != profile_id:
                raise NotFoundError(
                    "Video asset not found", details={"asset_id": asset_id}
                )
            if delete_files:
                for raw in {asset.file_path, asset.cover_path}:
                    if not raw:
                        continue
                    path = Path(raw)
                    if not path.is_file():
                        continue
                    if not self._is_generated_asset_path(path):
                        errors.append(
                            f"{path.name}: outside the generated output folders"
                        )
                        continue
                    try:
                        path.unlink()
                        deleted += 1
                    except OSError as exc:
                        errors.append(f"{path.name}: {exc.strerror or exc}")
            db.delete(asset)
            db.commit()
        if deleted:
            logger.info("video_asset_files_deleted", asset_id=asset_id, count=deleted)
        logger.info("video_asset_deleted", asset_id=asset_id, delete_files=delete_files)
        return deleted, errors

    def _is_generated_asset_path(self, path: Path) -> bool:
        try:
            resolved = path.resolve()
        except OSError:
            return False
        for root in (self._settings.videos_dir, self._settings.covers_dir):
            try:
                if resolved.is_relative_to(root.resolve()):
                    return True
            except OSError:
                continue
        return False

    def create_task(
        self,
        *,
        profile_id: str,
        session_id: str,
        task_type: VideoTaskType,
        orientation: RenderOrientation,
        template_id: str = FULL_REPLAY_TEMPLATE_ID,
        highlight_id: str | None = None,
        bgm_paths: list[str] | None = None,
        force: bool = False,
        time_splice: TimeSpliceSelection | None = None,
    ) -> VideoTask:
        resolved_bgm_paths = _validate_bgm_paths(list(bgm_paths or []), task_type)
        if time_splice is not None and task_type != VideoTaskType.FULL_MATCH:
            raise ValidationError(
                "时间段拼接仅支持完整对局视频",
                code="TIME_SPLICE_NOT_SUPPORTED",
            )
        playback_plan: PlaybackPlan | None = None
        time_splice_plan: PlaybackPlan | None = None
        if task_type == VideoTaskType.FULL_MATCH:
            if orientation != RenderOrientation.LANDSCAPE:
                raise ValidationError(
                    "完整对局模板固定为 16:9 横屏", code="TEMPLATE_ORIENTATION_MISMATCH"
                )
            resolved = self._templates.get(profile_id, template_id)
            template_id = resolved.template.id
            template_version = resolved.template.version
            if resolved.template.speed.active:
                playback_plan = self._ensure_playback_plan(
                    profile_id, session_id, template_id
                )
            if resolved.template.time_splice.enabled and time_splice is None:
                raise ValidationError(
                    "当前模板已启用时间段拼接，请先在对局素材中标记时间段",
                    code="TIME_SPLICE_REQUIRED",
                )
            if not resolved.template.time_splice.enabled and time_splice is not None:
                raise ValidationError(
                    "当前模板未启用时间段内容拼接",
                    code="TIME_SPLICE_DISABLED",
                )
        else:
            template_id = "phase4-highlight-v1"
            template_version = "phase4-v1"
        bgm_hash = (
            plan_config_hash(resolved_bgm_paths) if resolved_bgm_paths else None
        )
        with self._session_factory() as db:
            session = db.get(GameSession, session_id)
            if (
                session is None
                or session.profile_id != profile_id
                or session.deleted_at is not None
            ):
                raise NotFoundError("Game session not found", details={"session_id": session_id})
            recording = db.scalars(
                select(Recording).where(Recording.session_id == session_id)
            ).first()
            if recording is None:
                raise ValidationError("Session has no recording", code="NO_RECORDING")
            source_path = recording.output_path or recording.source_path
            if not source_path or not Path(source_path).is_file():
                raise ValidationError(
                    "Recording file is missing", code="RECORDING_FILE_MISSING"
                )
            if (
                task_type == VideoTaskType.FULL_MATCH
                and resolved.template.time_splice.enabled
                and time_splice is not None
            ):
                source_duration_ms = int(recording.duration_ms or 0)
                if source_duration_ms <= 0:
                    source_duration_ms = self._probe_source(Path(source_path)).duration_ms
                time_splice_plan = build_time_splice_plan(
                    session_id=session_id,
                    template=resolved.template,
                    selection=time_splice,
                    source_duration_ms=source_duration_ms,
                )
            active_plan = time_splice_plan or playback_plan
            plan_hash = None
            if active_plan is not None:
                plan_payload = active_plan.model_dump(mode="json")
                plan_payload.pop("generated_at", None)
                plan_hash = plan_config_hash(plan_payload)
            template_hash = (
                plan_config_hash(resolved.template.model_dump(mode="json"))
                if task_type == VideoTaskType.FULL_MATCH
                else None
            )
            key = _idempotency_key(
                session_id,
                task_type,
                orientation,
                highlight_id,
                template_id,
                plan_hash,
                bgm_hash,
                template_hash,
            )
            if force:
                key = f"{key}:{uuid4().hex[:8]}"
            highlight = None
            if task_type == VideoTaskType.SHORT:
                if highlight_id:
                    highlight = db.get(Highlight, highlight_id)
                    if highlight is None or highlight.session_id != session_id:
                        raise NotFoundError(
                            "Highlight not found", details={"highlight_id": highlight_id}
                        )
                else:
                    highlight = db.scalars(
                        select(Highlight)
                        .where(
                            Highlight.session_id == session_id,
                            Highlight.status.in_(["PROPOSED", "EDITED", "ACCEPTED"]),
                        )
                        .order_by(Highlight.score.desc())
                    ).first()
                if highlight is None:
                    raise ValidationError(
                        "Session has no highlight segment", code="NO_HIGHLIGHTS"
                    )
            existing = db.scalars(
                select(VideoTask).where(VideoTask.idempotency_key == key)
            ).first()
            if existing is not None:
                db.expunge(existing)
                return existing
            task = VideoTask(
                profile_id=profile_id,
                session_id=session_id,
                task_type=task_type.value,
                orientation=orientation.value,
                template_id=template_id,
                template_version=template_version,
                highlight_id=highlight.id if highlight else None,
                idempotency_key=key,
                params_json={
                    "orientation": orientation.value,
                    "template": template_id,
                    "template_version": template_version,
                    "template_hash": template_hash,
                    "highlight_id": highlight.id if highlight else None,
                    "bgm_paths": resolved_bgm_paths,
                    **(
                        {
                            "time_splice": {
                                "selection": time_splice.model_dump(mode="json"),
                                "plan": time_splice_plan.model_dump(mode="json"),
                            }
                        }
                        if time_splice_plan is not None and time_splice is not None
                        else {}
                    ),
                    **(
                        {
                            "playback_plan": {
                                "hash": plan_hash,
                                "strategy": active_plan.strategy,
                                "target_duration_ms": active_plan.target_duration_ms,
                                "estimated_output_ms": active_plan.output_duration_ms,
                                "reachable": active_plan.reachable,
                                "segments": len(active_plan.segments),
                            }
                        }
                        if active_plan is not None
                        else {}
                    ),
                },
                status=TaskStatus.QUEUED.value,
                progress=0.0,
                progress_message="queued",
            )
            db.add(task)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                existing = db.scalars(
                    select(VideoTask).where(VideoTask.idempotency_key == key)
                ).first()
                if existing is None:
                    raise
                db.expunge(existing)
                return existing
            db.refresh(task)
            db.expunge(task)
        self._enqueue(task.id)
        return task

    def retry_task(self, profile_id: str, task_id: str) -> VideoTask:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None or task.profile_id != profile_id:
                raise NotFoundError("Video task not found", details={"task_id": task_id})
            if task.status not in {TaskStatus.FAILED.value, TaskStatus.CANCELLED.value}:
                raise ConflictError(
                    "Only failed or cancelled tasks can be retried",
                    code="TASK_NOT_RETRYABLE",
                )
            task.status = TaskStatus.QUEUED.value
            task.progress = 0.0
            task.progress_message = "retry queued"
            task.error_code = None
            task.error_message = None
            task.cancel_requested = False
            task.retry_count += 1
            task.started_at = None
            task.completed_at = None
            db.commit()
            db.refresh(task)
            db.expunge(task)
        self._cancelled.discard(task_id)
        self._enqueue(task_id)
        return task

    def cancel_task(self, profile_id: str, task_id: str) -> VideoTask:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None or task.profile_id != profile_id:
                raise NotFoundError("Video task not found", details={"task_id": task_id})
            if task.status not in ACTIVE_STATUSES:
                raise ConflictError(
                    "Task is not running", code="TASK_NOT_ACTIVE"
                )
            task.cancel_requested = True
            if task.status == TaskStatus.QUEUED.value:
                task.status = TaskStatus.CANCELLED.value
                task.progress_message = "cancelled"
                task.completed_at = utcnow()
            db.commit()
            db.refresh(task)
            db.expunge(task)
        self._cancelled.add(task_id)
        return task

    # --------------------------------------------------------------- worker
    def _enqueue(self, task_id: str) -> None:
        if self._worker is None or self._worker.done():
            return
        self._queue.put_nowait(task_id)

    async def start(self) -> None:
        if self._worker is not None:
            return
        self._recover()
        self._worker = asyncio.create_task(self._run_worker(), name="video-worker")
        logger.info("video_worker_started")

    async def stop(self) -> None:
        self._stopping = True
        if self._worker is not None:
            self._worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None
        logger.info("video_worker_stopped")

    def _recover(self) -> None:
        with self._session_factory() as db:
            running = list(
                db.scalars(
                    select(VideoTask).where(VideoTask.status == TaskStatus.RUNNING.value)
                ).all()
            )
            for task in running:
                task.status = TaskStatus.QUEUED.value
                task.progress = 0.0
                task.progress_message = "recovered after restart"
            db.commit()
            queued = list(
                db.scalars(
                    select(VideoTask)
                    .where(VideoTask.status == TaskStatus.QUEUED.value)
                    .order_by(VideoTask.created_at)
                ).all()
            )
        for task in queued:
            self._queue.put_nowait(task.id)
        if queued:
            logger.info("video_tasks_recovered", count=len(queued))

    async def _run_worker(self) -> None:
        while not self._stopping:
            task_id = await self._queue.get()
            if task_id in self._active:
                continue
            self._active.add(task_id)
            try:
                await asyncio.to_thread(self.process_task, task_id)
            except Exception:
                logger.exception("video_task_crashed", task_id=task_id)
            finally:
                self._active.discard(task_id)
                self._queue.task_done()

    # --------------------------------------------------------------- process
    def process_task(self, task_id: str) -> None:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None or task.status in {
                TaskStatus.COMPLETED.value,
                TaskStatus.CANCELLED.value,
            }:
                return
            session = db.get(GameSession, task.session_id)
            if session is None or session.deleted_at is not None:
                self._fail(task_id, "SESSION_MISSING", "Game session no longer exists")
                return
            recording = db.scalars(
                select(Recording).where(Recording.session_id == task.session_id)
            ).first()
            if recording is None:
                self._fail(task_id, "NO_RECORDING", "Session has no recording")
                return
            source_path = Path(recording.output_path or recording.source_path or "")
            if not source_path.is_file():
                self._fail(task_id, "RECORDING_FILE_MISSING", str(source_path))
                return
            events = list(
                db.scalars(
                    select(GameEvent)
                    .where(GameEvent.session_id == task.session_id)
                    .order_by(GameEvent.event_time, GameEvent.id)
                ).all()
            )
            highlight = db.get(Highlight, task.highlight_id) if task.highlight_id else None
            task_type = VideoTaskType(task.task_type)
            orientation = RenderOrientation(task.orientation)
            task.status = TaskStatus.RUNNING.value
            task.started_at = utcnow()
            task.progress = 0.02
            task.progress_message = "preparing"
            task.error_code = None
            task.error_message = None
            db.commit()

        try:
            time_splice_plan: PlaybackPlan | None = None
            splice_params = (task.params_json or {}).get("time_splice")
            if isinstance(splice_params, dict) and isinstance(
                splice_params.get("plan"), dict
            ):
                time_splice_plan = PlaybackPlan.model_validate(splice_params["plan"])
            if (
                task_type == VideoTaskType.FULL_MATCH
                and task.template_id != LEGACY_FULL_TEMPLATE_ID
            ):
                self._render_full_replay(
                    task_id=task_id,
                    session=session,
                    recording=recording,
                    source_path=source_path,
                    profile_id=task.profile_id,
                    template_id=task.template_id,
                    bgm_paths=list(task.params_json.get("bgm_paths") or []),
                    time_splice_plan=time_splice_plan,
                )
            else:
                self._render_legacy_task(
                    task_id=task_id,
                    task=task,
                    session=session,
                    recording=recording,
                    source_path=source_path,
                    events=events,
                    highlight=highlight,
                    task_type=task_type,
                    orientation=orientation,
                )
        except RenderCancelled:
            self._mark_cancelled(task_id)
        except QualityCheckError as exc:
            self._fail(task_id, "QUALITY_CHECK_FAILED", str(exc))
        except Exception as exc:  # noqa: BLE001 - task failures must be persisted
            code = getattr(exc, "code", "RENDER_FAILED")
            self._fail(task_id, str(code), str(exc))

    def _render_legacy_task(
        self,
        *,
        task_id: str,
        task: VideoTask,
        session: GameSession,
        recording: Recording,
        source_path: Path,
        events: list[GameEvent],
        highlight: Highlight | None,
        task_type: VideoTaskType,
        orientation: RenderOrientation,
    ) -> None:
        source = self._probe_source(source_path)
        document = build_timeline(
            session=session,
            recording=recording,
            events=events,
            source=source,
            task_type=task_type,
            orientation=orientation,
            highlight=highlight,
        )
        self._update_task(
            task_id,
            timeline_json=document.to_payload(),
            progress=0.05,
            progress_message="timeline ready",
        )
        work_dir = self._layout.run_dir / "render" / task_id
        if work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)
        work_dir.mkdir(parents=True, exist_ok=True)
        write_ass(document, work_dir / "subtitles.ass")
        temp_video = work_dir / "output.mp4"

        render(
            document,
            temp_video,
            work_dir=work_dir,
            on_progress=self._progress_callback(task_id),
            is_cancelled=lambda: task_id in self._cancelled,
        )
        report = quality_report(
            temp_video,
            expected_duration_ms=document.total_duration_ms(),
            expected_width=document.width,
            expected_height=document.height,
        )
        self._log_qc_result(task_id, report)
        if report["status"] == "FAIL":
            raise QualityCheckError(_qc_failure_message(report))

        final_path = self._final_video_path(task, document)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temp_video, final_path)
        cover_path = self._layout.covers_dir / document.profile_id / document.session_id / (
            f"{_safe_name(task_type.value)}-{_safe_name(orientation.value)}-{task_id[:8]}.png"
        )
        render_cover(document, cover_path, cover_meta(session, document.total_duration_ms()))
        self._complete_task(
            task_id,
            title=document.title,
            resolution=f"{document.width}x{document.height}",
            template_value=document.template.value,
            template_id=task.template_id,
            duration_ms=document.total_duration_ms(),
            final_path=final_path,
            cover_path=cover_path,
            report=report,
        )
        logger.info(
            "video_rendered",
            task_id=task_id,
            session_id=document.session_id,
            status=report["status"],
            template=document.template.value,
            path=str(final_path),
        )

    def _ensure_playback_plan(
        self, profile_id: str, session_id: str, template_id: str
    ) -> PlaybackPlan:
        try:
            plan, stale = self._plans.get(profile_id, session_id, template_id)
        except NotFoundError:
            plan, _ = self._plans.generate(profile_id, session_id, template_id)
            return plan
        if stale:
            plan, _ = self._plans.generate(profile_id, session_id, template_id)
        return plan

    def _render_full_replay(
        self,
        *,
        task_id: str,
        session: GameSession,
        recording: Recording,
        source_path: Path,
        profile_id: str,
        template_id: str,
        bgm_paths: list[str] | None = None,
        time_splice_plan: PlaybackPlan | None = None,
    ) -> None:
        template: ReplayTemplate = _with_bgm_paths(
            self._templates.get(profile_id, template_id).template,
            list(bgm_paths or []),
        )
        playback_plan: PlaybackPlan | None = None
        if time_splice_plan is not None:
            playback_plan = time_splice_plan
        elif template.speed.active:
            playback_plan = self._ensure_playback_plan(
                profile_id, session.id, template.id
            )
        elif template.time_splice.enabled:
            raise ValidationError(
                "时间段拼接任务缺少已保存的时间段规划",
                code="TIME_SPLICE_PLAN_MISSING",
            )
        with self._session_factory() as db:
            profile = db.get(UserProfile, profile_id)
            player_name = profile.display_name if profile is not None else None
        source = self._probe_source(source_path)
        plan: ReplayPlan = build_replay_plan(
            session=session,
            recording=recording,
            source=source,
            template=template,
            player_name=player_name,
            playback_plan=playback_plan,
        )
        self._update_task(
            task_id,
            timeline_json=plan.to_payload(),
            template_version=template.version,
            progress=0.05,
            progress_message="timeline ready",
        )
        work_dir = self._layout.run_dir / "render" / task_id
        if work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)
        work_dir.mkdir(parents=True, exist_ok=True)
        assets = prepare_replay_assets(plan, template, work_dir)
        temp_video = work_dir / "output.mp4"
        result = render_replay(
            plan,
            template,
            assets,
            temp_video,
            work_dir=work_dir,
            encoder_selector=self._encoders,
            on_progress=self._progress_callback(task_id),
            is_cancelled=lambda: task_id in self._cancelled,
        )
        self._merge_params(task_id, {"encoder": result.encoder})
        report = quality_report(
            temp_video,
            expected_duration_ms=plan.total_duration_ms(),
            expected_width=plan.width,
            expected_height=plan.height,
            expected_audio_sample_rate=template.audio.sample_rate,
            loudness_target={
                "integrated_lufs": template.audio.target_lufs,
                "true_peak_db": template.audio.true_peak_db,
            },
            expected_silence=not plan.has_audio_content,
        )
        self._log_qc_result(task_id, report)
        if report["status"] == "FAIL":
            raise QualityCheckError(_qc_failure_message(report))

        final_path = (
            self._settings.videos_dir
            / profile_id
            / session.id
            / f"full-replay-{task_id[:8]}.mp4"
        )
        final_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temp_video, final_path)
        cover_path: Path | None = None
        cover_document = TimelineDocument(
            session_id=session.id,
            profile_id=profile_id,
            template=VideoTaskType.FULL_MATCH,
            orientation=RenderOrientation.LANDSCAPE,
            width=1920,
            height=1080,
            source=source,
            clips=[
                ClipSpec(
                    start_ms=0,
                    end_ms=max(1, min(source.duration_ms, plan.body_ms)),
                )
            ],
            title=plan.title,
            subtitle=plan.subtitle,
            created_at=plan.created_at,
        )
        if template.cover.enabled:
            cover_path = (
                self._layout.covers_dir
                / profile_id
                / session.id
                / f"full-replay-{task_id[:8]}.png"
            )
            render_cover(
                cover_document,
                cover_path,
                cover_meta(session, plan.total_duration_ms()),
                spec=template.cover,
            )
        self._complete_task(
            task_id,
            title=plan.title,
            resolution=f"{plan.width}x{plan.height}",
            template_value=plan.template,
            template_id=plan.template,
            duration_ms=plan.total_duration_ms(),
            final_path=final_path,
            cover_path=cover_path,
            report=report,
        )
        logger.info(
            "video_rendered",
            task_id=task_id,
            session_id=session.id,
            status=report["status"],
            template=plan.template,
            encoder=result.encoder,
            path=str(final_path),
        )

    @staticmethod
    def _log_qc_result(task_id: str, report: dict[str, Any]) -> None:
        logger.info(
            "video_qc_result",
            task_id=task_id,
            status=report.get("status"),
            loudness=report.get("loudness"),
            failed=[
                check["name"]
                for check in report["checks"]
                if not check["ok"] and not check["warn_only"]
            ],
        )

    def _progress_callback(self, task_id: str) -> ProgressCallback:
        last_progress = 0.05

        def on_progress(value: float, message: str) -> None:
            nonlocal last_progress
            if value - last_progress >= 0.04 or value >= 0.95:
                last_progress = value
                self._update_task(
                    task_id, progress=min(value, 0.9), progress_message=message
                )

        return on_progress

    def _merge_params(self, task_id: str, extra: dict[str, Any]) -> None:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None:
                return
            params = dict(task.params_json or {})
            params.update(extra)
            task.params_json = params
            db.commit()

    def _probe_source(self, path: Path) -> SourceSpec:
        from app.video.qc import probe_media

        media = probe_media(path)
        return SourceSpec(
            path=str(path),
            duration_ms=max(1, int(media["duration_ms"])),
            width=int(media["width"] or 1920),
            height=int(media["height"] or 1080),
            fps=float(media["fps"] or 60),
            has_audio=bool(media["has_audio"]),
            codec=media["video_codec"],
        )

    def _update_task(self, task_id: str, **fields: object) -> None:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None:
                return
            for key, value in fields.items():
                setattr(task, key, value)
            db.commit()

    def _fail(self, task_id: str, code: str, message: str) -> None:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None or task.status == TaskStatus.COMPLETED.value:
                return
            task.status = TaskStatus.FAILED.value
            task.error_code = code[:64]
            task.error_message = message[:4000]
            task.progress_message = "failed"
            task.completed_at = utcnow()
            db.commit()
        logger.error("video_task_failed", task_id=task_id, code=code)

    def _mark_cancelled(self, task_id: str) -> None:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None:
                return
            task.status = TaskStatus.CANCELLED.value
            task.progress_message = "cancelled"
            task.completed_at = utcnow()
            db.commit()
        logger.info("video_task_cancelled", task_id=task_id)

    def _final_video_path(self, task: VideoTask, document: TimelineDocument) -> Path:
        name = f"{_safe_name(document.template.value)}-{task.orientation.lower()}-{task.id[:8]}.mp4"
        return (
            self._settings.videos_dir
            / document.profile_id
            / document.session_id
            / name
        )

    def _complete_task(
        self,
        task_id: str,
        *,
        title: str,
        resolution: str,
        template_value: str,
        template_id: str | None,
        duration_ms: int,
        final_path: Path,
        cover_path: Path | None,
        report: dict[str, Any],
    ) -> None:
        with self._session_factory() as db:
            task = db.get(VideoTask, task_id)
            if task is None:
                return
            media: dict[str, Any] = report.get("media") or {}
            asset = VideoAsset(
                profile_id=task.profile_id,
                session_id=task.session_id,
                video_task_id=task.id,
                video_type=task.task_type,
                file_path=str(final_path),
                duration_ms=int(media.get("duration_ms") or duration_ms),
                resolution=resolution,
                file_size=int(media.get("size_bytes") or final_path.stat().st_size),
                title=title,
                description="Battlegrounds Studio 自动生成；原始录像未修改。",
                tags_json=["Battlegrounds", template_value],
                orientation=task.orientation,
                template_id=template_id,
                cover_path=str(cover_path) if cover_path is not None else None,
                quality_status=str(report.get("status")),
                quality_report_json=report,
            )
            db.add(asset)
            task.status = TaskStatus.COMPLETED.value
            task.progress = 1.0
            task.progress_message = "completed"
            task.output_path = str(final_path)
            task.completed_at = utcnow()
            db.commit()
            logger.info("video_asset_created", asset_id=asset.id, task_id=task.id)
