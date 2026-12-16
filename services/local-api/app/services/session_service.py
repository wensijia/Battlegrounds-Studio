from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import NotFoundError
from app.models.base import utcnow
from app.models.game import GameEvent, GameSession, Recording
from app.models.video import Highlight


class SessionService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def list_sessions(
        self,
        profile_id: str,
        limit: int = 50,
        offset: int = 0,
        recording_status: str | None = None,
    ) -> tuple[list[GameSession], int]:
        with self._session_factory() as session:
            conditions = [
                GameSession.profile_id == profile_id,
                GameSession.deleted_at.is_(None),
            ]
            if recording_status:
                conditions.append(GameSession.recording_status == recording_status)
            total = session.scalar(select(func.count(GameSession.id)).where(*conditions)) or 0
            rows = session.scalars(
                select(GameSession)
                .where(*conditions)
                .order_by(GameSession.started_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
            return list(rows), total

    def get_session(self, profile_id: str, session_id: str) -> GameSession:
        with self._session_factory() as session:
            row = session.get(GameSession, session_id)
            if row is None or row.profile_id != profile_id or row.deleted_at is not None:
                raise NotFoundError(
                    "Game session not found", details={"session_id": session_id}
                )
            return row

    def recording_for(self, session_id: str) -> Recording | None:
        with self._session_factory() as session:
            return session.scalars(
                select(Recording)
                .join(GameSession, GameSession.id == Recording.session_id)
                .where(
                    Recording.session_id == session_id,
                    GameSession.deleted_at.is_(None),
                )
            ).first()

    def event_counts(self, session_id: str) -> dict[str, int]:
        with self._session_factory() as session:
            rows = session.execute(
                select(GameEvent.event_type, func.count(GameEvent.id))
                .where(GameEvent.session_id == session_id)
                .group_by(GameEvent.event_type)
            ).all()
            return {str(event_type): int(count) for event_type, count in rows}

    def highlight_count(self, session_id: str) -> int:
        with self._session_factory() as session:
            return (
                session.scalar(
                    select(func.count(Highlight.id)).where(
                        Highlight.session_id == session_id
                    )
                )
                or 0
            )

    def list_recordings(
        self, profile_id: str, limit: int = 50, offset: int = 0
    ) -> tuple[list[Recording], int]:
        with self._session_factory() as session:
            total = (
                session.scalar(
                    select(func.count(Recording.id))
                    .join(GameSession, GameSession.id == Recording.session_id)
                    .where(
                        Recording.profile_id == profile_id,
                        GameSession.deleted_at.is_(None),
                    )
                )
                or 0
            )
            rows = session.scalars(
                select(Recording)
                .join(GameSession, GameSession.id == Recording.session_id)
                .where(
                    Recording.profile_id == profile_id,
                    GameSession.deleted_at.is_(None),
                )
                .order_by(Recording.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
            return list(rows), total

    def get_recording(self, profile_id: str, recording_id: str) -> Recording:
        with self._session_factory() as session:
            row = session.get(Recording, recording_id)
            if row is None or row.profile_id != profile_id:
                raise NotFoundError(
                    "Recording not found", details={"recording_id": recording_id}
                )
            return row

    def stats(self, profile_id: str, start_of_today: datetime) -> dict[str, object]:
        with self._session_factory() as session:
            total_sessions = (
                session.scalar(
                    select(func.count(GameSession.id)).where(
                        GameSession.profile_id == profile_id,
                        GameSession.deleted_at.is_(None),
                    )
                )
                or 0
            )
            today_sessions = (
                session.scalar(
                    select(func.count(GameSession.id)).where(
                        GameSession.profile_id == profile_id,
                        GameSession.started_at >= start_of_today,
                        GameSession.deleted_at.is_(None),
                    )
                )
                or 0
            )
            total_recordings = (
                session.scalar(
                    select(func.count(Recording.id))
                    .join(GameSession, GameSession.id == Recording.session_id)
                    .where(
                        Recording.profile_id == profile_id,
                        GameSession.deleted_at.is_(None),
                    )
                )
                or 0
            )
            today_recordings = (
                session.scalar(
                    select(func.count(Recording.id))
                    .join(GameSession, GameSession.id == Recording.session_id)
                    .where(
                        Recording.profile_id == profile_id,
                        Recording.created_at >= start_of_today,
                        GameSession.deleted_at.is_(None),
                    )
                )
                or 0
            )
            storage = (
                session.scalar(
                    select(func.coalesce(func.sum(Recording.file_size), 0))
                    .join(GameSession, GameSession.id == Recording.session_id)
                    .where(
                        Recording.profile_id == profile_id,
                        GameSession.deleted_at.is_(None),
                    )
                )
                or 0
            )
            last_started = session.scalar(
                select(func.max(GameSession.started_at)).where(
                    GameSession.profile_id == profile_id,
                    GameSession.deleted_at.is_(None),
                )
            )
        return {
            "sessions_total": int(total_sessions),
            "sessions_today": int(today_sessions),
            "recordings_total": int(total_recordings),
            "recordings_today": int(today_recordings),
            "storage_bytes": int(storage),
            "last_session_at": last_started.isoformat() if last_started else None,
        }

    def delete_session(
        self, profile_id: str, session_id: str, delete_files: bool = False
    ) -> tuple[int, list[str]]:
        """Soft-delete one session, raising when it is not visible to the profile."""
        deleted_ids, _, files_deleted, errors = self.delete_sessions(
            profile_id, [session_id], delete_files=delete_files
        )
        if not deleted_ids:
            raise NotFoundError(
                "Game session not found", details={"session_id": session_id}
            )
        return files_deleted, errors

    def delete_sessions(
        self, profile_id: str, session_ids: list[str], delete_files: bool = False
    ) -> tuple[list[str], list[str], int, list[str]]:
        """Soft-delete visible sessions owned by a profile.

        Unknown, already-deleted and other-profile IDs are returned as missing, so
        retrying the same request is safe. Raw recordings are preserved unless the
        caller explicitly opts in; only each recording's finalized output path (or
        its source path when no output exists) is removed.
        """
        deleted_ids: list[str] = []
        missing_ids: list[str] = []
        targets: list[Path] = []
        with self._session_factory() as session:
            rows = session.scalars(
                select(GameSession).where(
                    GameSession.id.in_(session_ids),
                    GameSession.profile_id == profile_id,
                    GameSession.deleted_at.is_(None),
                )
            ).all()
            by_id = {row.id: row for row in rows}
            now = utcnow()
            for session_id in session_ids:
                row = by_id.get(session_id)
                if row is None:
                    missing_ids.append(session_id)
                    continue
                row.deleted_at = now
                deleted_ids.append(session_id)

            if delete_files and deleted_ids:
                recordings = session.scalars(
                    select(Recording).where(Recording.session_id.in_(deleted_ids))
                ).all()
                for recording in recordings:
                    target = recording.output_path or recording.source_path
                    if target:
                        targets.append(Path(target))
            session.commit()

        files_deleted = 0
        errors: list[str] = []
        seen: set[str] = set()
        for path in targets:
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            if not path.is_file():
                continue
            try:
                path.unlink()
                files_deleted += 1
            except FileNotFoundError:
                continue
            except OSError as exc:
                errors.append(f"{path.name}: {exc.strerror or exc}")
        return deleted_ids, missing_ids, files_deleted, errors
