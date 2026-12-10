from __future__ import annotations

import asyncio
import threading
import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any

RECENT_EVENT_LIMIT = 200


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class EventBus:
    """In-process fan-out for WebSocket clients.

    ``publish`` is thread-safe so synchronous FastAPI handlers and the asyncio
    capture agent can share one bus. Events are never used as the source of
    truth: they only announce state changes that were already committed.
    """

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._recent: deque[dict[str, Any]] = deque(maxlen=RECENT_EVENT_LIMIT)
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, event_type: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        event = {
            "id": f"evt_{uuid.uuid4().hex[:12]}",
            "type": event_type,
            "payload": payload or {},
            "ts": utc_now_iso(),
        }
        with self._lock:
            self._recent.append(event)
        loop = self._loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._dispatch, event)
                return event
            except RuntimeError:
                pass
        self._dispatch(event)
        return event

    def _dispatch(self, event: dict[str, Any]) -> None:
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # A stalled browser must never block capture.
                continue

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=500)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    @property
    def recent(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._recent)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)
