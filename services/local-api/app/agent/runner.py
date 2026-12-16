from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import psutil
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.log_discovery import LogDirCandidate, discover_log_dirs
from app.agent.media import VideoMetadata
from app.agent.obs_recorder import (
    LEGACY_UNVERIFIED_MESSAGES,
    PENDING_VERIFICATION_PREFIX,
    Recorder,
    RecordingStopResult,
    probe_finalized,
)
from app.agent.parser import ParsedEvent, PowerLogParser
from app.agent.state import AgentState, LogStatus
from app.agent.tailer import PowerLogTailer
from app.core.config import Settings
from app.core.events import EventBus
from app.core.logging import get_logger
from app.core.paths import StorageLayout
from app.core.tooling import tooling_report
from app.domain.enums import (
    AnalysisStatus,
    GameEventType,
    RecordingStatus,
    SessionSource,
)
from app.models.base import utcnow
from app.models.game import GameEvent, GameSession, LogSourceState, Recording
from app.schemas.agent import AgentStatusOut, LogSourceOut, ToolingOut
from app.services.config_service import ConfigService
from app.services.profile_service import ProfileService

logger = get_logger(__name__)

ProcessDetector = Callable[[list[str]], str | None]

# A recording whose file exists but could not be read at stop time is verified
# again in the background instead of being reported as a failure.
VERIFY_MAX_ATTEMPTS = 8
VERIFY_BACKOFF_SECONDS = 15.0
VERIFY_PROBE_SECONDS = 5.0

#: Unanalyzed first-place sessions re-enqueued when the agent starts.
ANALYSIS_RECOVERY_LIMIT = 3
ANALYSIS_FLUSH_TIMEOUT = 120.0


def detect_process(names: list[str]) -> str | None:
    wanted = {name.casefold() for name in names}
    try:
        for process in psutil.process_iter(["name"]):
            name = (process.info.get("name") or "").casefold()
            if name in wanted:
                return name
    except (psutil.Error, OSError):
        return None
    return None


def live_game_offset(path: Path) -> int | None:
    """Return the byte offset of the CREATE_GAME line of a game still in progress.

    ``Power.log`` also contains finished games. Rewinding to the last
    ``CREATE_GAME`` is only safe when no terminal ``PLAYSTATE``/``STATE`` marker
    follows it; otherwise the agent would replay a completed game as a new
    session.
    """
    try:
        data = path.read_bytes()
    except OSError:
        return None
    start = -1
    end = -1
    offset = 0
    for line in data.splitlines(keepends=True):
        # PowerTaskList duplicates every GameState line and the parser ignores
        # that stream, so a CREATE_GAME seen only there cannot start a session.
        if b"PowerTaskList.DebugPrintPower()" in line:
            offset += len(line)
            continue
        if b"CREATE_GAME" in line:
            start = offset
        terminal_playstate = b"tag=PLAYSTATE" in line and (
            b"value=WON" in line or b"value=LOST" in line or b"value=TIED" in line
        )
        terminal_state = b"tag=STATE" in line and b"value=COMPLETE" in line
        if terminal_playstate or terminal_state:
            end = offset
        offset += len(line)
    if start >= 0 and start > end:
        return start
    return None


class CaptureAgent:
    def __init__(
        self,
        settings: Settings,
        layout: StorageLayout,
        session_factory: sessionmaker[Session],
        events: EventBus,
        config: ConfigService,
        profiles: ProfileService,
        recorder: Recorder | None = None,
        detector: ProcessDetector | None = None,
        discovery: Callable[..., list[LogDirCandidate]] = discover_log_dirs,
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._session_factory = session_factory
        self._events = events
        self._config = config
        self._profiles = profiles
        self._recorder = recorder or Recorder(settings)
        self._detector = detector or detect_process
        self._discovery = discovery

        self._task: asyncio.Task[None] | None = None
        self._verify_task: asyncio.Task[None] | None = None
        self._analysis_task: asyncio.Task[None] | None = None
        self._analysis_queue: asyncio.Queue[str] | None = None
        self._analysis_queued: set[str] = set()
        self._analysis_idle = asyncio.Event()
        self._analysis_idle.set()
        self._stop_event = asyncio.Event()
        self._state = AgentState.STOPPED
        self._started_at: datetime | None = None
        self._updated_at: datetime | None = None
        self._last_error: str | None = None

        self._active_session_id: str | None = None
        self._active_recording_id: str | None = None
        self._active_source = SessionSource.LOG
        self._recording_started_at: datetime | None = None
        self._recording_triggered = False
        self._stop_due_monotonic: float | None = None
        self._stop_reason = "GAME_ENDED"
        self._pending_result: str | None = None
        self._pending_rank: int | None = None
        self._pending_log_start = False

        self._parser = PowerLogParser()
        self._tailer: PowerLogTailer | None = None
        self._log_path: Path | None = None
        self._log_status = LogStatus.UNKNOWN
        self._log_detail: str | None = None
        self._log_size = 0
        self._last_line_at: datetime | None = None
        self._discovery_at = 0.0
        self._live_check_at = 0.0
        self._line_no = 0
        self._selected: LogDirCandidate | None = None

        self._process_name: str | None = None
        self._process_seen_since: float | None = None
        self._process_absent_since: float | None = None
        self._device_id: str | None = None
        self._last_obs_check = 0.0

    # ------------------------------------------------------------------ status
    def status(self) -> AgentStatusOut:
        obs = self._recorder.status()
        profile = self._profiles.active_profile()
        tools = tooling_report()
        missing_tools = sorted(name for name, path in tools.items() if path is None)
        log = LogSourceOut(
            path=str(self._log_path) if self._log_path else None,
            exists=self._log_path is not None and self._log_path.is_file(),
            offset_bytes=self._tailer.offset if self._tailer else 0,
            file_size=self._log_size,
            last_line_at=self._last_line_at,
            status=self._log_status.value,
            detail=self._log_detail,
        )
        return AgentStatusOut(
            running=self._task is not None and not self._task.done(),
            enabled=self._settings.agent.enabled,
            state=self._state.value,
            game_process_detected=self._process_name is not None,
            game_process_names=list(self._settings.agent.process_names),
            active_profile_id=profile.id if profile else None,
            active_session_id=self._active_session_id,
            obs=obs,
            log_source=log,
            tools=ToolingOut(
                ffmpeg=tools.get("ffmpeg"),
                ffprobe=tools.get("ffprobe"),
                missing=missing_tools,
            ),
            last_error=self._last_error,
            started_at=self._started_at,
            updated_at=self._updated_at,
        )

    def log_candidates(self) -> list[LogDirCandidate]:
        values = self._config.values()
        manual = Path(values.capture_log_dir) if values.capture_log_dir else None
        env_dir = Path(self._settings.agent.log_dir) if self._settings.agent.log_dir else None
        return self._discovery(manual, env_dir)

    def rescan(self) -> None:
        self._discovery_at = 0.0
        self._selected = None

    # ------------------------------------------------------------------- start
    async def start(self) -> None:
        if not self._settings.agent.enabled:
            self._state = AgentState.DISABLED
            return
        if self._task is not None and not self._task.done():
            return
        self._recover()
        self._stop_event = asyncio.Event()
        self._started_at = utcnow()
        self._state = AgentState.STARTING
        self._task = asyncio.create_task(self._run(), name="bgs-capture-agent")
        self._events.publish("agent.started", {"started_at": self._started_at.isoformat()})
        logger.info("agent_started")
        self.schedule_verification()
        self._ensure_analysis_worker()
        self._enqueue_pending_analyses()

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=30)
            except TimeoutError:
                self._task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        # Cancelled after the capture loop so its final ``_finish_session`` can
        # still enqueue; unfinished analyses are re-enqueued on the next start.
        for task_attr in ("_analysis_task", "_verify_task"):
            task: asyncio.Task[None] | None = getattr(self, task_attr)
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        self._analysis_task = None
        self._verify_task = None
        self._analysis_queue = None
        self._analysis_queued.clear()
        self._analysis_idle.set()
        await self._recorder.close()
        self._state = AgentState.STOPPED
        self._events.publish("agent.stopped", {})

    # --------------------------------------------------------------------- run
    async def _run(self) -> None:
        logger.info("agent_loop_started")
        try:
            while not self._stop_event.is_set():
                try:
                    await self._tick()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # keep the agent alive
                    self._last_error = str(exc)
                    logger.exception("agent_tick_failed")
                    self._state = AgentState.ERROR
                interval = self._poll_interval()
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                except TimeoutError:
                    continue
        finally:
            await self._finish_session("APP_SHUTDOWN")
            logger.info("agent_loop_stopped")

    def _poll_interval(self) -> float:
        try:
            values = self._config.values()
        except Exception:
            return max(0.5, self._settings.agent.poll_interval_seconds)
        if self._tailer is not None and self._log_path and self._log_path.is_file():
            return max(0.3, min(values.capture_poll_seconds, 1.0))
        return max(0.5, values.capture_poll_seconds)

    async def _tick(self) -> None:
        self._updated_at = utcnow()
        profile = self._profiles.active_profile()
        if profile is None:
            self._state = AgentState.WAITING_FOR_PROFILE
            return
        if self._device_id is None:
            device = self._profiles.ensure_device(profile.id, self._settings.agent.device_name)
            self._device_id = device.id

        values = self._config.values()
        now_monotonic = time.monotonic()
        process_name = self._detector(self._settings.agent.process_names)
        self._track_process(process_name, now_monotonic)

        if not self._recorder.is_connected and now_monotonic - self._last_obs_check > 15:
            self._last_obs_check = now_monotonic
            await self._recorder.ensure_connected()

        self._refresh_log_source(values.capture_log_dir, now_monotonic)
        await self._poll_log()

        if self._stop_due_monotonic is not None and now_monotonic >= self._stop_due_monotonic:
            await self._finish_session(self._stop_reason)

        if self._pending_log_start and self._active_session_id is None:
            self._pending_log_start = False
            await self._begin_session(SessionSource.LOG, 0.9)

        await self._maybe_fallback(values, process_name, now_monotonic)
        self._update_state(process_name)

    def _track_process(self, process_name: str | None, now: float) -> None:
        previous = self._process_name
        self._process_name = process_name
        if process_name is not None:
            self._process_absent_since = None
            if self._process_seen_since is None:
                self._process_seen_since = now
            if previous is None:
                # A new game launch gets a fresh timestamped log folder.
                self.rescan()
        else:
            self._process_seen_since = None
            if self._process_absent_since is None:
                self._process_absent_since = now

    def _update_state(self, process_name: str | None) -> None:
        if self._active_session_id is not None:
            if self._stop_due_monotonic is not None:
                self._state = AgentState.FINALIZING
            elif self._recorder.is_recording:
                self._state = AgentState.RECORDING
            else:
                self._state = AgentState.GAME_DETECTED
            return
        if process_name is not None:
            self._state = AgentState.GAME_DETECTED
        else:
            self._state = AgentState.WAITING_FOR_GAME

    # ------------------------------------------------------------------- logs
    def _refresh_log_source(self, override: str | None, now: float) -> None:
        if now - self._discovery_at < 30:
            # Avoid rescanning disks on every poll, but attach the tailer as
            # soon as the game creates Power.log in the already-known directory.
            if self._tailer is None and self._log_path is not None and self._log_path.is_file():
                self._tailer = self._new_tailer(self._log_path)
                self._log_status = LogStatus.OK
                self._log_detail = None
            return
        if self._active_session_id is not None:
            # Keep the log source stable until the session is finalized. Switching
            # files mid-session would replay unrelated games into this session.
            return
        self._discovery_at = now
        manual = Path(override) if override else None
        env_dir = Path(self._settings.agent.log_dir) if self._settings.agent.log_dir else None
        candidates = self._discovery(manual, env_dir)
        chosen = next((c for c in candidates if c.has_power_log), None)
        if chosen is None:
            chosen = next((c for c in candidates if c.exists), None)
        if chosen is None:
            self._selected = None
            self._log_status = LogStatus.NOT_CONFIGURED
            self._log_detail = "Hearthstone log directory was not found"
            self._log_path = None
            self._tailer = None
            return
        self._selected = chosen
        path = chosen.path / self._settings.agent.log_file_name
        self._log_detail = None
        if not chosen.exists:
            self._log_status = LogStatus.MISSING
            self._log_detail = str(chosen.path)
            self._log_path = path
            self._tailer = None
            return
        if path != self._log_path:
            self._log_path = path
            self._tailer = None
            self._parser.reset()
        if not path.is_file():
            self._log_status = LogStatus.MISSING
            self._log_detail = (
                f"{path.name} not found in {path.parent}. "
                "It is created when a game starts; if it never appears, enable "
                "verbose logging in Hearthstone's log.config."
            )
            self._tailer = None
            return
        if self._tailer is None:
            self._tailer = self._new_tailer(path)
        self._log_status = LogStatus.OK

    def _new_tailer(self, path: Path) -> PowerLogTailer:
        self._line_no = 0
        stored: LogSourceState | None = None
        try:
            with self._session_factory() as session:
                stored = session.scalars(
                    select(LogSourceState).where(LogSourceState.path == str(path))
                ).first()
        except Exception:
            logger.exception("log_state_load_failed", path=str(path))
        live_offset = live_game_offset(path)
        try:
            created_at = path.stat().st_ctime
        except OSError:
            created_at = 0.0
        if stored is not None:
            offset = stored.offset_bytes
            # A restart in the middle of a game can leave the stored offset at
            # EOF, after the CREATE_GAME line. Rewind to the current game's
            # first line so the session and OBS recording are not missed.
            if live_offset is not None and live_offset < offset:
                offset = live_offset
                logger.info("log_tailer_rewind", path=str(path), offset=offset)
        elif live_offset is not None:
            offset = live_offset
        else:
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            # Power.log is created when a match starts. If the agent attaches
            # while the file is still small, start at the beginning instead of
            # EOF so the CREATE_GAME line is never skipped. A large file is a
            # completed match (or a reconnect dump) and must not be replayed.
            if size <= 2 * 1024 * 1024 and time.time() - created_at < 300:
                offset = 0
                logger.info(
                    "log_tailer_fresh_start", path=str(path), size=size
                )
            else:
                offset = size
        if offset > 0:
            logger.info("log_tailer_start", path=str(path), offset=offset)
        return PowerLogTailer(
            path,
            offset=offset,
            max_bytes_per_poll=self._settings.agent.catchup_max_bytes,
        )

    async def _poll_log(self) -> None:
        if self._tailer is None:
            return
        result = self._tailer.poll()
        if (
            result.lines
            and self._active_session_id is None
            and time.monotonic() - self._live_check_at >= 3
        ):
            self._live_check_at = time.monotonic()
            live_offset = live_game_offset(self._tailer.path)
            if live_offset is not None and live_offset < self._tailer.offset:
                # The agent attached after CREATE_GAME (eg. the file appeared
                # late or was unreadable). Rewind and replay the live match so
                # the session and OBS recording are not lost. Poll again in
                # this same tick: returning here would discard the replayed
                # lines and the next tick would rewind again, which can delay
                # the session for the whole match.
                logger.warning(
                    "log_late_attach",
                    path=str(self._tailer.path),
                    offset=live_offset,
                    previous_offset=self._tailer.offset,
                )
                self._tailer = PowerLogTailer(
                    self._tailer.path,
                    offset=live_offset,
                    max_bytes_per_poll=self._settings.agent.catchup_max_bytes,
                )
                self._parser.reset()
                self._line_no = 0
                self._log_status = LogStatus.OK
                self._log_detail = None
                result = self._tailer.poll()
        if result.error:
            if self._log_path and not self._log_path.exists():
                self._log_status = LogStatus.MISSING
            else:
                self._log_status = LogStatus.READ_ERROR
            self._log_detail = result.error
            self._tailer = None
            return
        self._log_size = result.file_size
        if result.rotated:
            logger.info("power_log_rotated", path=str(self._tailer.path))
            self._events.publish("log.rotated", {"path": str(self._tailer.path)})
            if self._active_session_id is not None:
                await self._finish_session("LOG_ROTATED")
            self._parser.reset()
        if not result.lines:
            return
        self._last_line_at = utcnow()
        keep_raw = False
        with contextlib.suppress(Exception):
            keep_raw = self._config.values().privacy_keep_raw_lines
        events: list[ParsedEvent] = []
        for line in result.lines:
            self._line_no += 1
            events.extend(
                replace(event, source_line_no=self._line_no)
                for event in self._parser.feed(line)
            )
        self._persist_offset(result.offset, result.file_size)
        await self._handle_events(events, keep_raw)

    def _persist_offset(self, offset: int, file_size: int) -> None:
        if self._log_path is None:
            return
        path = str(self._log_path)
        try:
            with self._session_factory() as session:
                row = session.scalars(
                    select(LogSourceState).where(LogSourceState.path == path)
                ).first()
                profile = self._profiles.active_profile()
                if row is None:
                    row = LogSourceState(
                        path=path,
                        profile_id=profile.id if profile else None,
                        offset_bytes=offset,
                        file_size=file_size,
                        updated_at=utcnow(),
                    )
                    session.add(row)
                else:
                    row.offset_bytes = offset
                    row.file_size = file_size
                    row.updated_at = utcnow()
                session.commit()
        except Exception:
            logger.exception("log_state_save_failed", path=path)

    async def _handle_events(self, events: list[ParsedEvent], keep_raw: bool) -> None:
        if not events:
            return
        for event in events:
            if event.event_type is GameEventType.GAME_STARTED:
                if self._active_session_id is None:
                    await self._begin_session(SessionSource.LOG, event.confidence)
                else:
                    logger.debug("game_started_while_active")
            elif event.event_type is GameEventType.MINION_PURCHASED:
                await self._maybe_start_recruit_recording(event)
            elif event.event_type is GameEventType.PLAYER_RESULT:
                rank = event.payload.get("rank")
                if isinstance(rank, int) and rank > 0:
                    self._pending_rank = rank
                logger.info("player_result", rank=rank)
            elif event.event_type is GameEventType.GAME_ENDED:
                if self._active_session_id is not None and self._stop_due_monotonic is None:
                    values = self._config.values()
                    # Power.log's GAME_ENDED is emitted as the result animation
                    # begins. Keep recording for a short configurable tail, then
                    # stop automatically without waiting for the player to click
                    # through the result screen.
                    self._stop_due_monotonic = time.monotonic() + max(
                        0.0, values.capture_post_game_delay_seconds
                    )
                    self._stop_reason = "GAME_ENDED"
                    self._pending_result = str(event.payload.get("result") or "") or None
                    self._state = AgentState.FINALIZING
                    self._pending_log_start = True
                logger.info("game_ended", result=event.payload.get("result"))
            await self._store_event(event, keep_raw)

    async def _maybe_start_recruit_recording(self, event: ParsedEvent) -> None:
        """Start OBS at the first live minion purchase after hero selection.

        Power.log has no reliable "hero selection locked" marker. A non-snapshot
        purchase is the first passive-log fact that proves the game board is in
        the recruit phase, so it is used as a best-effort recording boundary.
        """
        if self._active_session_id is None:
            return
        if self._active_source is not SessionSource.LOG:
            return
        if self._recording_started_at is not None or self._recording_triggered:
            return
        if event.confidence < 0.8 or event.payload.get("snapshot") is True:
            return
        event_time = utcnow()
        raw_time = event.payload.get("event_time")
        if isinstance(raw_time, str):
            with contextlib.suppress(ValueError):
                event_time = datetime.fromisoformat(raw_time)
        if event_time < utcnow() - timedelta(seconds=30):
            logger.info(
                "recruit_trigger_ignored_historical",
                event_time=event_time.isoformat(),
            )
            return
        logger.info("first_recruit_detected", session_id=self._active_session_id)
        await self._start_recording()

    async def _store_event(self, event: ParsedEvent, keep_raw: bool) -> None:
        if self._active_session_id is None:
            return
        event_time = utcnow()
        raw_time = event.payload.get("event_time")
        if isinstance(raw_time, str):
            with contextlib.suppress(ValueError):
                event_time = datetime.fromisoformat(raw_time)
        video_time_ms: int | None = None
        if self._recording_started_at is not None:
            delta = (event_time - self._recording_started_at).total_seconds() * 1000
            video_time_ms = max(0, int(delta))
        try:
            with self._session_factory() as session:
                session.add(
                    GameEvent(
                        session_id=self._active_session_id,
                        event_type=event.event_type.value,
                        event_time=event_time,
                        video_time_ms=video_time_ms,
                        source="POWER_LOG",
                        evidence_level=event.evidence_level or "DIRECT",
                        verification_status=event.verification_status or "VERIFIED",
                        raw_reference=(
                            f"{self._log_path}:{event.source_line_no}"
                            if self._log_path is not None and event.source_line_no is not None
                            else None
                        ),
                        source_line_no=event.source_line_no,
                        confidence=event.confidence,
                        payload_json=dict(event.payload),
                        parser_version=PowerLogParser.version,
                        raw_line=(event.raw_line[:4000] if keep_raw and event.raw_line else None),
                    )
                )
                if event.event_type is GameEventType.HERO_IDENTIFIED:
                    game = session.get(GameSession, self._active_session_id)
                    if game is not None:
                        card_id = event.payload.get("hero_card_id")
                        hero_name = event.payload.get("hero_name")
                        if isinstance(card_id, str) and card_id and not game.hero_id:
                            game.hero_id = card_id
                        if isinstance(hero_name, str) and hero_name and not game.hero_name:
                            game.hero_name = hero_name
                session.commit()
        except Exception:
            logger.exception("game_event_save_failed", event_type=event.event_type.value)

    # ---------------------------------------------------------------- sessions
    async def _begin_session(
        self,
        source: SessionSource,
        confidence: float,
        started_at: datetime | None = None,
        *,
        start_recording: bool | None = None,
    ) -> None:
        profile = self._profiles.active_profile()
        if profile is None:
            self._state = AgentState.WAITING_FOR_PROFILE
            return
        if self._device_id is None:
            self._device_id = self._profiles.ensure_device(
                profile.id, self._settings.agent.device_name
            ).id
        session = GameSession(
            profile_id=profile.id,
            device_id=self._device_id,
            started_at=started_at or utcnow(),
            source=source.value,
            confidence=confidence,
            recording_status=RecordingStatus.PENDING.value,
            analysis_status=AnalysisStatus.PENDING.value,
            log_path=str(self._tailer.path)
            if source is SessionSource.LOG and self._tailer is not None
            else None,
            log_start_offset=self._tailer.offset
            if source is SessionSource.LOG and self._tailer is not None
            else None,
        )
        recording = Recording(
            profile_id=profile.id,
            status=RecordingStatus.STARTING.value,
            source="MOCK" if self._recorder.mode == "mock" else "OBS",
        )
        try:
            with self._session_factory() as db:
                db.add(session)
                db.flush()
                recording.session_id = session.id
                db.add(recording)
                db.commit()
                session_id = session.id
                recording_id = recording.id
        except Exception as exc:
            self._last_error = f"Could not create game session: {exc}"
            logger.exception("session_create_failed")
            return

        self._active_session_id = session_id
        self._active_recording_id = recording_id
        self._active_source = source
        self._pending_result = None
        self._pending_rank = None
        self._stop_due_monotonic = None
        self._recording_triggered = False
        should_start = (
            start_recording
            if start_recording is not None
            else source is not SessionSource.LOG
        )
        if not should_start:
            self._state = AgentState.GAME_DETECTED
            self._events.publish(
                "session.started",
                {
                    "session_id": session_id,
                    "profile_id": profile.id,
                    "source": source.value,
                    "recording": False,
                    "waiting_for_recruit": True,
                },
            )
            logger.info(
                "session_detected_waiting_for_recruit",
                session_id=session_id,
                source=source.value,
            )
            return
        await self._start_recording()

    async def _start_recording(self) -> None:
        session_id = self._active_session_id
        recording_id = self._active_recording_id
        if session_id is None or recording_id is None:
            return
        if self._recording_started_at is not None or self._recording_triggered:
            return
        self._recording_triggered = True
        profile = self._profiles.active_profile()
        profile_id = profile.id if profile is not None else None
        source = self._active_source
        try:
            recording_source = await self._recorder.start(session_id)
            self._recording_started_at = utcnow()
            with self._session_factory() as db:
                row = db.get(Recording, recording_id)
                if row is not None:
                    row.source = recording_source.value
                    row.status = RecordingStatus.RECORDING.value
                    row.started_at = self._recording_started_at
                game = db.get(GameSession, session_id)
                if game is not None:
                    game.recording_status = RecordingStatus.RECORDING.value
                db.commit()
            self._state = AgentState.RECORDING
            self._last_error = None
            self._events.publish(
                "session.started",
                {
                    "session_id": session_id,
                    "profile_id": profile_id,
                    "source": source.value,
                    "recording": True,
                },
            )
            self._events.publish(
                "recording.started",
                {"session_id": session_id, "recording_id": recording_id},
            )
            logger.info("session_started", session_id=session_id, source=source.value)
        except Exception as exc:
            self._recording_started_at = None
            self._recording_triggered = False
            message = str(exc)
            self._last_error = message
            with self._session_factory() as db:
                row = db.get(Recording, recording_id)
                if row is not None:
                    row.status = RecordingStatus.FAILED.value
                    row.error_message = message
                game = db.get(GameSession, session_id)
                if game is not None:
                    game.recording_status = RecordingStatus.FAILED.value
                    game.error_message = message
                db.commit()
            self._events.publish(
                "recording.failed",
                {"session_id": session_id, "error": message},
            )
            logger.warning("recording_start_failed", session_id=session_id, error=message)
            self._state = AgentState.GAME_DETECTED

    async def _finish_session(
        self, reason: str, result_rank: int | None = None
    ) -> None:
        session_id = self._active_session_id
        if session_id is None:
            return
        effective_rank = result_rank if result_rank is not None else self._pending_rank
        self._stop_due_monotonic = None
        self._pending_log_start = False
        result: RecordingStopResult | None = None
        if self._recorder.is_recording:
            result = await self._recorder.stop()
        self._recording_started_at = None
        self._recording_triggered = False
        ended_at = utcnow()
        status = RecordingStatus.INTERRUPTED
        try:
            with self._session_factory() as db:
                session_row = db.get(GameSession, session_id)
                recording_row = (
                    db.get(Recording, self._active_recording_id)
                    if self._active_recording_id
                    else None
                )
                if result is not None:
                    metadata = result.metadata
                    if recording_row is not None:
                        recording_row.source = result.source.value
                        recording_row.source_path = (
                            str(result.source_path) if result.source_path else None
                        )
                        recording_row.output_path = (
                            str(result.source_path) if result.source_path else None
                        )
                        awaiting_verification = bool(
                            result.error
                            and result.error.startswith(PENDING_VERIFICATION_PREFIX)
                        )
                        if metadata is not None and metadata.playable and not result.error:
                            new_status = RecordingStatus.COMPLETED.value
                        elif awaiting_verification:
                            new_status = RecordingStatus.PENDING.value
                        else:
                            new_status = RecordingStatus.FAILED.value
                        recording_row.status = new_status
                        recording_row.duration_ms = result.duration_ms
                        recording_row.ended_at = ended_at
                        recording_row.error_message = result.error
                        if metadata is not None:
                            recording_row.file_size = metadata.file_size
                            recording_row.codec = metadata.codec
                            recording_row.resolution = (
                                f"{metadata.width}x{metadata.height}"
                                if metadata.width and metadata.height
                                else None
                            )
                            recording_row.fps = metadata.fps
                        elif result.file_size is not None:
                            recording_row.file_size = result.file_size
                        status = RecordingStatus(recording_row.status)
                elif recording_row is not None:
                    if recording_row.status == RecordingStatus.STARTING.value:
                        recording_row.status = RecordingStatus.FAILED.value
                        recording_row.error_message = "Recording never started"
                    status = RecordingStatus(recording_row.status)
                if session_row is not None:
                    session_row.ended_at = ended_at
                    session_row.stop_reason = reason
                    if effective_rank is not None:
                        session_row.result_rank = effective_rank
                    session_row.recording_status = status.value
                    if self._pending_result:
                        summary = dict(session_row.summary_json or {})
                        summary["result"] = self._pending_result
                        session_row.summary_json = summary
                db.commit()
        except Exception:
            logger.exception("session_finalize_failed", session_id=session_id)
        logger.info(
            "session_finished",
            session_id=session_id,
            reason=reason,
            recording_status=status.value,
        )
        self._events.publish(
            "session.ended",
            {
                "session_id": session_id,
                "reason": reason,
                "recording_status": status.value,
                "recording_path": str(result.source_path)
                if result and result.source_path
                else None,
            },
        )
        if status == RecordingStatus.PENDING:
            self.schedule_verification()
        if (
            self._settings.analysis_auto_first_place
            and effective_rank == 1
            and status == RecordingStatus.COMPLETED
        ):
            self.enqueue_auto_analysis(session_id)
        self._active_session_id = None
        self._active_recording_id = None
        self._pending_result = None
        self._pending_rank = None
        self._stop_reason = "GAME_ENDED"
        self._state = AgentState.WAITING_FOR_GAME

    # ---------------------------------------------------------------- fallback
    async def _maybe_fallback(
        self, values: Any, process_name: str | None, now: float
    ) -> None:
        if self._active_session_id is not None:
            if self._active_source is SessionSource.PROCESS_FALLBACK and process_name is None or (
                self._active_source is SessionSource.LOG
                and process_name is None
                and self._process_absent_since is not None
                and now - self._process_absent_since > 30
                and self._stop_due_monotonic is None
            ):
                await self._finish_session("PROCESS_EXITED")
            return
        if not values.capture_fallback_record or not values.capture_auto_record:
            return
        if not self._settings.agent.process_fallback_enabled:
            return
        if process_name is None or self._process_seen_since is None:
            return
        log_available = self._log_path is not None and self._log_path.is_file()
        if log_available:
            return
        seen_for = now - self._process_seen_since
        if seen_for < values.capture_fallback_seconds:
            return
        logger.info("fallback_session_starting", process=process_name, seen_for=seen_for)
        await self._begin_session(
            SessionSource.PROCESS_FALLBACK, 0.5, start_recording=True
        )

    # ---------------------------------------------------------------- recovery
    def _recover(self) -> None:
        now = utcnow()
        try:
            with self._session_factory() as session:
                open_sessions = session.scalars(
                    select(GameSession).where(GameSession.ended_at.is_(None))
                ).all()
                for game in open_sessions:
                    game.ended_at = now
                    game.stop_reason = "AGENT_RESTART"
                    if game.recording_status in {
                        RecordingStatus.RECORDING.value,
                        RecordingStatus.STARTING.value,
                    }:
                        game.recording_status = RecordingStatus.INTERRUPTED.value
                        game.error_message = "Application restarted during recording"
                    recording = session.scalars(
                        select(Recording).where(Recording.session_id == game.id)
                    ).first()
                    if recording is not None and recording.status in {
                        RecordingStatus.RECORDING.value,
                        RecordingStatus.STARTING.value,
                    }:
                        recording.status = RecordingStatus.INTERRUPTED.value
                        recording.error_message = "Application restarted during recording"
                        recording.ended_at = now
                stale = session.scalars(
                    select(Recording).where(
                        Recording.status.in_(
                            [RecordingStatus.RECORDING.value, RecordingStatus.STARTING.value]
                        )
                    )
                ).all()
                for recording in stale:
                    recording.status = RecordingStatus.INTERRUPTED.value
                    recording.error_message = "Application restarted during recording"
                    recording.ended_at = now
                session.commit()
                if open_sessions:
                    logger.warning("recovered_open_sessions", count=len(open_sessions))
        except Exception:
            logger.exception("recovery_failed")

    # ----------------------------------------------------------- verification
    def schedule_verification(self) -> None:
        """Re-probe recordings that exist on disk but could not be verified.

        ``ffprobe`` can fail while OBS still finishes a file, when the tool was
        installed after the terminal that launched the API, or under a
        transient antivirus lock. The file itself is often fine, so the agent
        keeps retrying in the background instead of reporting a hard failure.
        """

        if self._verify_task is not None and not self._verify_task.done():
            return
        self._verify_task = asyncio.create_task(
            self._verify_pending_recordings(), name="bgs-recording-verifier"
        )

    def _pending_verifications(self) -> list[tuple[str, str, str]]:
        try:
            with self._session_factory() as db:
                rows = db.scalars(
                    select(Recording).where(
                        Recording.source_path.is_not(None),
                        or_(
                            Recording.error_message.like(
                                f"{PENDING_VERIFICATION_PREFIX}%"
                            ),
                            and_(
                                Recording.status == RecordingStatus.FAILED.value,
                                Recording.error_message.in_(LEGACY_UNVERIFIED_MESSAGES),
                            ),
                        ),
                    )
                ).all()
        except Exception:
            logger.exception("verification_lookup_failed")
            return []
        return [
            (row.id, row.session_id, row.source_path)
            for row in rows
            if row.source_path
        ]

    async def _verify_pending_recordings(self) -> None:
        reasons: dict[str, str] = {}
        failures = 0
        while failures < VERIFY_MAX_ATTEMPTS:
            pending = self._pending_verifications()
            if not pending:
                return
            remaining: dict[str, str] = {}
            verified: list[str] = []
            for recording_id, session_id, path_text in pending:
                path = Path(path_text)
                try:
                    probe = await probe_finalized(
                        path, timeout_seconds=VERIFY_PROBE_SECONDS
                    )
                except Exception as exc:  # never kill the verification pass
                    logger.exception(
                        "verification_probe_failed", recording_id=recording_id
                    )
                    remaining[recording_id] = f"probe crashed: {exc}"
                    continue
                metadata = probe.metadata
                if metadata is not None and metadata.playable:
                    self._apply_verification(
                        recording_id, session_id, path, metadata
                    )
                    verified.append(session_id)
                else:
                    remaining[recording_id] = probe.reason or "unknown probe failure"
            if verified:
                logger.info("recordings_verified", count=len(verified))
                for session_id in verified:
                    self.enqueue_auto_analysis(session_id)
            if not remaining:
                continue
            reasons.update(remaining)
            failures += 1
            if failures < VERIFY_MAX_ATTEMPTS:
                await asyncio.sleep(VERIFY_BACKOFF_SECONDS * failures)
        # Only rows that are still unverified may fail: a later round can have
        # healed a recording that failed earlier.
        for recording_id, _session_id, _path in self._pending_verifications():
            self._fail_verification(
                recording_id, reasons.get(recording_id, "unknown probe failure")
            )

    def _auto_analysis_eligible(self, session_id: str) -> bool:
        """Whether a verified recording should still trigger auto analysis."""

        if not self._settings.analysis_auto_first_place:
            return False
        try:
            with self._session_factory() as db:
                game = db.get(GameSession, session_id)
                if game is None or game.deleted_at is not None:
                    return False
                return (
                    game.recording_status == RecordingStatus.COMPLETED.value
                    and game.result_rank == 1
                    and game.analysis_status == AnalysisStatus.PENDING.value
                )
        except Exception:
            logger.exception("auto_analysis_check_failed", session_id=session_id)
            return False

    async def _start_auto_analysis(self, session_id: str) -> None:
        try:
            from app.services.analysis_service import AnalysisService

            service = AnalysisService(
                self._settings, self._layout, self._session_factory
            )
            await asyncio.to_thread(
                service.analyze_session, session_id, "AUTO_FIRST_PLACE", False
            )
            logger.info("analysis_auto_started", session_id=session_id)
        except Exception:
            logger.exception("analysis_auto_failed", session_id=session_id)

    # --------------------------------------------------------------- analysis
    def _ensure_analysis_worker(self) -> asyncio.Queue[str]:
        """Create the single-worker auto-analysis queue on demand."""

        if self._analysis_queue is None:
            self._analysis_queue = asyncio.Queue()
        if self._analysis_task is None or self._analysis_task.done():
            self._analysis_task = asyncio.create_task(
                self._analysis_worker(), name="bgs-auto-analysis"
            )
        return self._analysis_queue

    def enqueue_auto_analysis(self, session_id: str) -> None:
        """Queue an automatic analysis without blocking the capture loop.

        Analyses take minutes; awaiting them delayed the next game's recording
        start. The queue keeps one job at a time and de-duplicates by session,
        and the database stays the source of truth so a restart re-enqueues any
        first-place session that was never analyzed.
        """

        if session_id in self._analysis_queued:
            return
        self._analysis_queued.add(session_id)
        self._analysis_idle.clear()
        self._ensure_analysis_worker().put_nowait(session_id)
        logger.info("auto_analysis_queued", session_id=session_id)

    async def _analysis_worker(self) -> None:
        queue = self._analysis_queue
        assert queue is not None
        while True:
            session_id = await queue.get()
            try:
                if self._auto_analysis_eligible(session_id):
                    await self._start_auto_analysis(session_id)
                else:
                    logger.info("auto_analysis_skipped", session_id=session_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("auto_analysis_job_failed", session_id=session_id)
            finally:
                self._analysis_queued.discard(session_id)
                queue.task_done()
                if queue.empty():
                    self._analysis_idle.set()

    async def flush_analysis_jobs(self) -> None:
        """Wait until the analysis queue is drained (shutdown and tests)."""

        if self._analysis_task is None:
            return
        try:
            await asyncio.wait_for(
                self._analysis_idle.wait(), ANALYSIS_FLUSH_TIMEOUT
            )
        except TimeoutError:
            logger.warning("analysis_queue_flush_timeout")

    def _enqueue_pending_analyses(self) -> None:
        """Re-enqueue first-place sessions a previous run never analyzed."""

        if not self._settings.analysis_auto_first_place:
            return
        try:
            with self._session_factory() as db:
                rows = db.scalars(
                    select(GameSession)
                    .where(
                        GameSession.deleted_at.is_(None),
                        GameSession.recording_status
                        == RecordingStatus.COMPLETED.value,
                        GameSession.analysis_status == AnalysisStatus.PENDING.value,
                        GameSession.result_rank == 1,
                    )
                    .order_by(GameSession.ended_at.desc())
                    .limit(ANALYSIS_RECOVERY_LIMIT)
                ).all()
                session_ids = [row.id for row in rows]
        except Exception:
            logger.exception("analysis_queue_recover_failed")
            return
        for session_id in session_ids:
            self.enqueue_auto_analysis(session_id)
        if session_ids:
            logger.info("analysis_queue_recovered", count=len(session_ids))

    def _apply_verification(
        self,
        recording_id: str,
        session_id: str,
        path: Path,
        metadata: VideoMetadata,
    ) -> None:
        try:
            with self._session_factory() as db:
                recording = db.get(Recording, recording_id)
                if recording is None:
                    return
                recording.status = RecordingStatus.COMPLETED.value
                recording.error_message = None
                recording.file_size = metadata.file_size
                recording.codec = metadata.codec
                recording.resolution = (
                    f"{metadata.width}x{metadata.height}"
                    if metadata.width and metadata.height
                    else None
                )
                recording.fps = metadata.fps
                if metadata.duration_ms:
                    recording.duration_ms = metadata.duration_ms
                game = db.get(GameSession, session_id)
                if game is not None and game.deleted_at is None:
                    game.recording_status = RecordingStatus.COMPLETED.value
                    game.error_message = None
                db.commit()
        except Exception:
            logger.exception("recording_verification_failed", recording_id=recording_id)
            return
        logger.info(
            "recording_verified",
            recording_id=recording_id,
            session_id=session_id,
            path=str(path),
        )
        self._events.publish(
            "recording.verified",
            {
                "session_id": session_id,
                "recording_id": recording_id,
                "recording_path": str(path),
            },
        )

    def _fail_verification(self, recording_id: str, reason: str) -> None:
        message = f"Recording file could not be verified: {reason}"
        try:
            with self._session_factory() as db:
                recording = db.get(Recording, recording_id)
                if recording is None:
                    return
                recording.status = RecordingStatus.FAILED.value
                recording.error_message = message
                game = db.get(GameSession, recording.session_id)
                if game is not None and game.deleted_at is None:
                    game.recording_status = RecordingStatus.FAILED.value
                    game.error_message = message
                db.commit()
        except Exception:
            logger.exception("recording_verification_update_failed")
            return
        logger.warning(
            "recording_verification_exhausted",
            recording_id=recording_id,
            reason=reason,
        )

    async def _shutdown_session(self) -> None:
        if self._active_session_id is not None:
            await self._finish_session("APP_SHUTDOWN")
