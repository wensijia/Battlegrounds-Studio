from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["events"])

HEARTBEAT_SECONDS = 20.0


@router.websocket("/ws")
async def event_stream(websocket: WebSocket) -> None:
    """Push committed state-change notifications to the desktop UI.

    The socket is a convenience channel only: clients must treat the REST API
    and SQLite as the source of truth after reconnect.
    """
    await websocket.accept()
    container = websocket.app.state.container
    bus = container.events
    queue = bus.subscribe()
    try:
        await websocket.send_json(
            {
                "type": "ws.ready",
                "payload": {
                    "recent": bus.recent[-25:],
                    "agent_state": container.agent.status().state,
                },
            }
        )
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
            except TimeoutError:
                await websocket.send_json({"type": "ws.ping", "payload": {}})
                continue
            await websocket.send_json(event)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(queue)
