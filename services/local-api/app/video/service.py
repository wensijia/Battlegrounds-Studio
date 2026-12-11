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
from app.models.video import Highlight, VideoAsset, VideoTask
from app.video.cover import render_cover
from app.video.ffmpeg import RenderCancelled, render
from app.video.qc import QualityCheckError, quality_report
from app.video.subtitles import write_ass
from app.video.templates import build_timeline, cover_meta
from app.video.timeline import SourceSpec, TimelineDocument

logger = get_logger(__name__)

ACTIVE_STATUSES = {TaskStatus.QUEUED.value, TaskStatus.RUNNING.value}


def _idempotency_key(
    session_id: str,
    task_type: VideoTaskType,
    orientation: RenderOrientation,
    highlight_id: str | None,
) -> str:
    return f"render:{session_id}:{task_type.value}:{orientation.value}:{highlight_id or 'auto'}"


def _safe_name(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in value)[:80]


class VideoService:
    def __init__(
        self,
        settings: Settings,
        layout: StorageLayout,
        session_factory: sessionmaker[Session],
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._session_factory = session_factory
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
    def create_task(
        self,
        *,
        profile_id: str,
        session_id: str,
        task_type: VideoTaskType,
        orientation: RenderOrientation,
        highlight_id: str | None = None,
        force: bool = False,
    ) -> VideoTask:
        key = _idempotency_key(session_id, task_type, orientation, highlight_id)
        if force:
            key = f"{key}:{uuid4().hex[:8]}"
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
                highlight_id=highlight.id if highlight else None,
                idempotency_key=key,
                params_json={
                    "orientation": orientation.value,
                    "template": "phase4-v1",
                    "highlight_id": highlight.id if highlight else None,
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
            last_progress = 0.05

            def on_progress(value: float, message: str) -> None:
                nonlocal last_progress
                if value - last_progress >= 0.04 or value >= 0.95:
                    last_progress = value
                    self._update_task(
                        task_id, progress=min(value, 0.9), progress_message=message
                    )

            render(
                document,
                temp_video,
                work_dir=work_dir,
                on_progress=on_progress,
                is_cancelled=lambda: task_id in self._cancelled,
            )
            report = quality_report(
                temp_video,
                expected_duration_ms=document.total_duration_ms(),
                expected_width=document.width,
                expected_height=document.height,
            )
            if report["status"] == "FAIL":
                failed = [c["name"] for c in report["checks"] if not c["ok"] and not c["warn_only"]]
                raise QualityCheckError("QC failed: " + ", ".join(failed))

            final_path = self._final_video_path(task, document)
            final_path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temp_video, final_path)
            cover_path = self._layout.covers_dir / document.profile_id / document.session_id / (
                f"{_safe_name(task_type.value)}-{_safe_name(orientation.value)}-{task_id[:8]}.png"
            )
            render_cover(document, cover_path, cover_meta(session, document.total_duration_ms()))
            self._complete_task(task_id, document, final_path, cover_path, report)
            logger.info(
                "video_rendered",
                task_id=task_id,
                session_id=document.session_id,
                status=report["status"],
                path=str(final_path),
            )
        except RenderCancelled:
            self._mark_cancelled(task_id)
        except QualityCheckError as exc:
            self._fail(task_id, "QUALITY_CHECK_FAILED", str(exc))
        except Exception as exc:  # noqa: BLE001 - task failures must be persisted
            code = getattr(exc, "code", "RENDER_FAILED")
            self._fail(task_id, str(code), str(exc))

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
        document: TimelineDocument,
        final_path: Path,
        cover_path: Path,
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
                duration_ms=int(media.get("duration_ms") or document.total_duration_ms()),
                resolution=f"{document.width}x{document.height}",
                file_size=int(media.get("size_bytes") or final_path.stat().st_size),
                title=document.title,
                description="Battlegrounds Studio 自动生成；原始录像未修改。",
                tags_json=["Battlegrounds", document.template.value],
                orientation=task.orientation,
                cover_path=str(cover_path),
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
