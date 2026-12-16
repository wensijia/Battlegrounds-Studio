from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException
from websockets.protocol import State

from app.agent.media import VideoMetadata, render_mock_recording
from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class ObsError(Exception):
    """Base class for OBS integration errors."""


class ObsAuthError(ObsError):
    pass


class ObsNotConnected(ObsError):
    pass


class ObsRequestError(ObsError):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class ObsClient(Protocol):
    @property
    def is_connected(self) -> bool: ...

    @property
    def server_version(self) -> str | None: ...

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def start_record(self, session_id: str | None = None) -> None: ...

    async def stop_record(self) -> str | None: ...

    async def get_record_status(self) -> dict[str, Any]: ...

    async def get_version(self) -> dict[str, Any]: ...


def _obs_auth(password: str, salt: str, challenge: str) -> str:
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(
        hashlib.sha256((secret + challenge).encode()).digest()
    ).decode()


class ObsWebSocketClient:
    """Minimal obs-websocket 5.x client using the JSON protocol."""

    def __init__(
        self,
        host: str,
        port: int,
        password: str | None,
        timeout_seconds: float = 5.0,
        request_timeout_seconds: float | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.password = password
        self.timeout_seconds = timeout_seconds
        self.request_timeout_seconds = request_timeout_seconds or timeout_seconds
        self._ws: ClientConnection | None = None
        self._reader: asyncio.Task[None] | None = None
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._sequence = 0
        self._server_version: str | None = None

    @property
    def uri(self) -> str:
        return f"ws://{self.host}:{self.port}"

    @property
    def is_connected(self) -> bool:
        return self._ws is not None and self._ws.state is State.OPEN

    @property
    def server_version(self) -> str | None:
        return self._server_version

    async def connect(self) -> None:
        if self.is_connected:
            return
        try:
            self._ws = await connect(
                self.uri,
                open_timeout=self.timeout_seconds,
                close_timeout=2,
                max_size=8 * 1024 * 1024,
            )
        except (TimeoutError, OSError, WebSocketException) as exc:
            self._ws = None
            raise ObsNotConnected(f"Cannot connect to OBS at {self.uri}: {exc}") from exc
        try:
            hello_raw = await asyncio.wait_for(self._ws.recv(), self.timeout_seconds)
            hello = json.loads(hello_raw)
            if hello.get("op") != 0:
                raise ObsError("Unexpected hello message from OBS")
            data = hello.get("d") or {}
            rpc_version = int(data.get("rpcVersion", 1))
            identify: dict[str, Any] = {
                "rpcVersion": rpc_version,
                "eventSubscriptions": 0,
            }
            auth_data = data.get("authentication")
            if auth_data:
                if not self.password:
                    raise ObsAuthError(
                        "OBS requires a WebSocket password but none is configured"
                    )
                identify["authentication"] = _obs_auth(
                    self.password,
                    str(auth_data.get("salt", "")),
                    str(auth_data.get("challenge", "")),
                )
            await self._ws.send(json.dumps({"op": 1, "d": identify}))
            identified_raw = await asyncio.wait_for(self._ws.recv(), self.timeout_seconds)
            identified = json.loads(identified_raw)
            if identified.get("op") != 2:
                raise ObsAuthError("OBS rejected the WebSocket authentication")
        except ObsError:
            await self.disconnect()
            raise
        except (TimeoutError, OSError, WebSocketException, ValueError) as exc:
            await self.disconnect()
            raise ObsNotConnected(f"OBS handshake failed: {exc}") from exc
        self._reader = asyncio.create_task(self._read_loop())
        try:
            version = await self.get_version()
            self._server_version = str(version.get("obsWebSocketVersion") or "5.x")
        except ObsError as exc:  # version is informational only
            logger.warning("obs_version_unavailable", error=str(exc))

    async def disconnect(self) -> None:
        if self._reader is not None:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reader
            self._reader = None
        if self._ws is not None:
            ws, self._ws = self._ws, None
            with contextlib.suppress(Exception):
                await ws.close()
        for future in self._pending.values():
            if not future.done():
                future.set_exception(ObsNotConnected("OBS connection closed"))
        self._pending.clear()

    async def _read_loop(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                message = json.loads(raw)
                op = message.get("op")
                data = message.get("d") or {}
                if op == 7:
                    request_id = data.get("requestId")
                    future = self._pending.pop(str(request_id), None)
                    if future is not None and not future.done():
                        future.set_result(data)
                elif op == 9:
                    break
        except (WebSocketException, OSError, ValueError, asyncio.CancelledError):
            pass
        finally:
            ws = self._ws
            if ws is not None:
                with contextlib.suppress(Exception):
                    await ws.close()
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(ObsNotConnected("OBS connection lost"))
            self._pending.clear()

    async def request(
        self, request_type: str, request_data: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if self._ws is None:
            raise ObsNotConnected("OBS is not connected")
        self._sequence += 1
        request_id = f"bgs-{self._sequence}"
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[request_id] = future
        message = {
            "op": 6,
            "d": {
                "requestType": request_type,
                "requestId": request_id,
                "requestData": request_data or {},
            },
        }
        try:
            await self._ws.send(json.dumps(message))
            response = await asyncio.wait_for(future, self.request_timeout_seconds)
        except TimeoutError as exc:
            self._pending.pop(request_id, None)
            raise ObsRequestError(f"OBS request {request_type} timed out") from exc
        except WebSocketException as exc:
            self._pending.pop(request_id, None)
            raise ObsNotConnected(f"OBS connection lost: {exc}") from exc
        status = response.get("requestStatus") or {}
        if not status.get("result", False):
            raise ObsRequestError(
                f"OBS rejected {request_type}: {status.get('comment') or 'unknown error'}",
                code=status.get("code"),
            )
        return response.get("responseData") or {}

    async def get_version(self) -> dict[str, Any]:
        return await self.request("GetVersion")

    async def start_record(self, session_id: str | None = None) -> None:
        await self.request("StartRecord")

    async def stop_record(self) -> str | None:
        data = await self.request("StopRecord")
        path = data.get("outputPath")
        return str(path) if path else None

    async def get_record_status(self) -> dict[str, Any]:
        return await self.request("GetRecordStatus")


class MockObsClient:
    """Deterministic fake OBS used only when ``BGS_OBS__MODE=mock``."""

    def __init__(self, recordings_dir: Path) -> None:
        self._recordings_dir = recordings_dir
        self._connected = False
        self._started_at: datetime | None = None
        self._session_id: str | None = None
        self._last_metadata: VideoMetadata | None = None

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def server_version(self) -> str | None:
        return "mock-obs-5.x"

    async def connect(self) -> None:
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    async def get_version(self) -> dict[str, Any]:
        return {
            "obsVersion": "30.0.0-mock",
            "obsWebSocketVersion": "5.x-mock",
        }

    async def get_record_status(self) -> dict[str, Any]:
        return {"outputActive": self._started_at is not None}

    async def start_record(self, session_id: str | None = None) -> None:
        self._connected = True
        self._started_at = datetime.now(UTC)
        self._session_id = session_id

    async def stop_record(self) -> str | None:
        if self._started_at is None:
            return None
        elapsed = (datetime.now(UTC) - self._started_at).total_seconds()
        self._started_at = None
        session_id = self._session_id or "unknown"
        destination = (
            self._recordings_dir
            / session_id
            / f"mock-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.mp4"
        )
        try:
            metadata = await render_mock_recording(destination, elapsed)
        except Exception:
            logger.exception("mock_recording_failed", session_id=session_id)
            raise
        self._last_metadata = metadata
        return str(destination)


def build_obs_client(settings: Settings) -> ObsClient:
    if settings.obs.mode == "mock":
        return MockObsClient(settings.recordings_dir)
    password = None
    if settings.obs.password_secret:
        try:
            from app.core.security import create_secret_store

            store = create_secret_store(settings.secrets_dir)
            password = store.get(settings.obs.password_secret)
        except Exception:
            logger.exception("obs_password_unavailable")
            password = None
    return ObsWebSocketClient(
        host=settings.obs.host,
        port=settings.obs.port,
        password=password,
        timeout_seconds=settings.obs.connect_timeout_seconds,
        request_timeout_seconds=settings.obs.request_timeout_seconds,
    )
