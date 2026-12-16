from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.agent.media import VideoMetadata, probe_video_detailed
from app.agent.obs import (
    MockObsClient,
    ObsClient,
    ObsError,
    ObsNotConnected,
    ObsRequestError,
    build_obs_client,
)
from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.enums import RecordingSource
from app.schemas.agent import ObsStatusOut

logger = get_logger(__name__)

FINALIZE_POLL_SECONDS = 0.5

#: Recordings whose file exists but could not be verified yet keep this prefix
#: in ``error_message`` so the background verifier can heal them later.
PENDING_VERIFICATION_PREFIX = "PENDING_VERIFICATION: "

#: Messages older versions produced for the same condition.
LEGACY_UNVERIFIED_MESSAGES = (
    "Recording file is missing or not a playable video",
)


@dataclass(frozen=True, slots=True)
class FinalizeProbe:
    """Outcome of waiting for OBS to finish muxing a recording."""

    metadata: VideoMetadata | None
    reason: str | None
    file_size: int | None


async def probe_finalized(path: Path, timeout_seconds: float = 20.0) -> FinalizeProbe:
    """Probe until OBS has finished muxing the file.

    ``StopRecord`` can resolve while the muxer still holds the file, so a
    single ffprobe run would mark a perfectly good recording as failed. Wait
    for a playable probe whose size is stable across two consecutive polls and
    keep the last failure reason for diagnostics.
    """

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds
    previous_size = -1
    best_size: int | None = None
    reason: str | None = None
    while True:
        outcome = await probe_video_detailed(path)
        metadata = outcome.metadata
        if metadata is not None:
            best_size = metadata.file_size
            if (
                metadata.playable
                and metadata.file_size > 0
                and metadata.file_size == previous_size
            ):
                return FinalizeProbe(metadata, None, metadata.file_size)
            previous_size = metadata.file_size
            reason = f"{path} is not a finalized playable video yet"
        else:
            reason = outcome.error
            size = await _file_size(path)
            if size is not None:
                best_size = size
        if loop.time() >= deadline:
            return FinalizeProbe(None, reason, best_size)
        await asyncio.sleep(FINALIZE_POLL_SECONDS)


async def _file_size(path: Path) -> int | None:
    try:
        return (await asyncio.to_thread(path.stat)).st_size
    except OSError:
        return None


@dataclass(slots=True)
class RecordingStopResult:
    source_path: Path | None
    source: RecordingSource
    duration_ms: int | None
    metadata: VideoMetadata | None
    error: str | None
    file_size: int | None = None


class Recorder:
    """Wraps an OBS client with retry, status and metadata probing."""

    def __init__(self, settings: Settings, client: ObsClient | None = None) -> None:
        self._settings = settings
        self._client = client
        self._recording = False
        self._session_id: str | None = None
        self._started_at: datetime | None = None
        self._last_error: str | None = None
        self._next_attempt_at: float = 0.0
        self._mode = settings.obs.mode

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def is_connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    def status(self) -> ObsStatusOut:
        client = self._client
        return ObsStatusOut(
            mode=self._mode,
            configured=client is not None,
            connected=bool(client and client.is_connected),
            recording=self._recording,
            server_version=client.server_version if client else None,
            last_error=self._last_error,
            mock=self._mode == "mock",
        )

    async def ensure_connected(self, force: bool = False) -> bool:
        if self._client is not None and self._client.is_connected:
            return True
        if self._mode == "mock":
            if self._client is None:
                self._client = MockObsClient(self._settings.recordings_dir)
            try:
                await self._client.connect()
                return True
            except Exception as exc:
                self._last_error = str(exc)
                return False
        now = asyncio.get_running_loop().time()
        if not force and now < self._next_attempt_at:
            return False
        self._next_attempt_at = now + 10.0
        if self._client is None:
            self._client = build_obs_client(self._settings)
        try:
            await self._client.connect()
            self._last_error = None
            logger.info("obs_connected", version=self._client.server_version)
            return True
        except ObsError as exc:
            self._last_error = str(exc)
            logger.warning("obs_connect_failed", error=str(exc))
            return False
        except Exception as exc:  # defensive: never kill the agent loop
            self._last_error = f"Unexpected OBS error: {exc}"
            logger.exception("obs_connect_unexpected")
            return False

    async def start(self, session_id: str) -> RecordingSource:
        """Start recording, rebuilding the OBS connection between attempts.

        ``StartRecord`` fails with an opaque "unknown error" when the previous
        output was not cleanly stopped or the websocket session went stale, so
        a fresh connection plus a short retry is worth more than a failed game.
        A recording OBS already has running is adopted instead of duplicated.
        """

        source = RecordingSource.MOCK if self._mode == "mock" else RecordingSource.OBS
        attempts = max(1, self._settings.obs.start_attempts)
        retry_seconds = max(0.0, self._settings.obs.start_retry_seconds)
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            connected = await self.ensure_connected(force=attempt > 1)
            if not connected or self._client is None:
                raise ObsNotConnected(self._last_error or "OBS is not connected")
            if await self._adopt_active_recording(session_id, attempt):
                return source
            try:
                await self._client.start_record(session_id)
            except (ObsRequestError, ObsNotConnected, ObsError) as exc:
                last_error = exc
                logger.warning(
                    "obs_start_failed",
                    session_id=session_id,
                    attempt=attempt,
                    attempts=attempts,
                    error=str(exc),
                )
                if attempt >= attempts:
                    break
                await self.reset_client()
                await asyncio.sleep(retry_seconds * attempt)
                continue
            self._mark_recording(session_id)
            logger.info(
                "recording_started",
                session_id=session_id,
                mode=self._mode,
                attempt=attempt,
            )
            return source
        if last_error is not None:
            raise last_error
        raise ObsRequestError("OBS rejected StartRecord")

    def _mark_recording(self, session_id: str) -> None:
        self._recording = True
        self._session_id = session_id
        self._started_at = datetime.now(UTC)
        self._last_error = None

    async def _record_active(self) -> bool | None:
        """Return OBS ``outputActive`` or ``None`` when it cannot be queried."""

        client = self._client
        if client is None:
            return None
        status_fn = getattr(client, "get_record_status", None)
        if status_fn is None:
            return None
        try:
            status = await status_fn()
        except ObsError:
            return None
        except Exception:
            logger.exception("obs_record_status_failed")
            return None
        return bool(status.get("outputActive"))

    async def _adopt_active_recording(self, session_id: str, attempt: int) -> bool:
        """Adopt a recording OBS is already running.

        A previous game leaves the output active when ``StopRecord`` failed, and
        users can start OBS manually. Starting again would be rejected, so keep
        the existing output: ``StopRecord`` still returns its path when the
        session ends.
        """

        if not await self._record_active():
            return False
        self._mark_recording(session_id)
        logger.warning(
            "recording_adopted", session_id=session_id, attempt=attempt
        )
        return True

    async def stop(self) -> RecordingStopResult:
        source = RecordingSource.MOCK if self._mode == "mock" else RecordingSource.OBS
        if not self._recording or self._client is None:
            return RecordingStopResult(None, source, None, None, "No active recording")
        started = self._started_at
        path: Path | None = None
        error: str | None = None
        try:
            raw_path = await asyncio.wait_for(
                self._client.stop_record(),
                timeout=self._settings.obs.stop_timeout_seconds,
            )
            if raw_path:
                path = Path(raw_path)
        except ObsRequestError as exc:
            error = str(exc)
            logger.warning("obs_stop_rejected", error=error)
        except (ObsNotConnected, ObsError) as exc:
            error = str(exc)
            logger.warning("obs_stop_failed", error=error)
        except TimeoutError:
            error = "Timed out waiting for OBS to stop recording"
            logger.warning("obs_stop_timeout")
        except Exception as exc:
            error = f"Unexpected error while stopping recording: {exc}"
            logger.exception("obs_stop_unexpected")
        finally:
            self._recording = False
            self._session_id = None
            elapsed = (
                int((datetime.now(UTC) - started).total_seconds() * 1000)
                if started
                else None
            )
            self._started_at = None

        metadata: VideoMetadata | None = None
        file_size: int | None = None
        if path is not None:
            try:
                probe = await probe_finalized(
                    path, timeout_seconds=self._settings.obs.finalize_timeout_seconds
                )
            except Exception:
                logger.exception("recording_probe_failed", path=str(path))
                probe = FinalizeProbe(None, "probe crashed unexpectedly", None)
            metadata = probe.metadata
            file_size = probe.file_size
            if metadata is None:
                detail = probe.reason or "unknown reason"
                logger.warning(
                    "recording_not_verified", path=str(path), reason=detail
                )
                if error is None:
                    error = (
                        f"{PENDING_VERIFICATION_PREFIX}OBS reported {path} "
                        f"but it could not be verified yet ({detail})"
                        if file_size
                        else f"Recording file is missing or not a playable video ({detail})"
                    )
        elif error is None:
            error = "OBS did not report an output file"
        duration = metadata.duration_ms if metadata else elapsed
        return RecordingStopResult(path, source, duration, metadata, error, file_size)

    async def test_connection(self) -> dict[str, object]:
        ok = await self.ensure_connected(force=True)
        version = None
        if ok and self._client is not None:
            try:
                data = await self._client.get_version()
                version = data.get("obsWebSocketVersion")
            except ObsError as exc:
                self._last_error = str(exc)
        return {
            "connected": ok,
            "server_version": version,
            "error": self._last_error,
            "mode": self._mode,
        }

    async def reset_client(self) -> None:
        """Drop the current client so new credentials/configuration are used."""
        if self._recording:
            return
        if self._client is not None:
            try:
                await self._client.disconnect()
            except Exception:
                logger.exception("obs_disconnect_failed")
        self._client = None
        self._last_error = None
        self._next_attempt_at = 0.0

    async def close(self) -> None:
        if self._recording:
            await self.stop()
        if self._client is not None:
            try:
                await self._client.disconnect()
            except Exception:
                logger.exception("obs_disconnect_failed")
