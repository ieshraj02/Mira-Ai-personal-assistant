"""Authenticated realtime channel shared by all clients.

Protocol (JSON text frames):
  1. Client connects to /ws and, within AUTH_TIMEOUT seconds, sends
     {"type": "auth", "token": "<access token>"}. Tokens are not accepted in the URL so they
     don't end up in proxy or server logs.
  2. Server replies {"type": "ready", "user_id": ..., "device_id": ...} or closes with 4401.
  3. {"type": "ping"} -> {"type": "pong"}. Later phases add assistant state, streaming
     responses, task updates and cross-device sync events on this channel.
"""

import asyncio
import json

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.api.deps import authenticate_token

router = APIRouter()

AUTH_TIMEOUT = 5.0
CLOSE_UNAUTHORIZED = 4401
CLOSE_PROTOCOL = 4400


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    app = ws.app
    try:
        first = await asyncio.wait_for(ws.receive_text(), timeout=AUTH_TIMEOUT)
        msg = json.loads(first)
        if msg.get("type") != "auth" or not isinstance(msg.get("token"), str):
            await ws.close(code=CLOSE_PROTOCOL, reason="expected auth message")
            return
        async with app.state.sessionmaker() as session:
            principal = await authenticate_token(session, app.state.settings, msg["token"])
    except (TimeoutError, json.JSONDecodeError, AttributeError):
        await ws.close(code=CLOSE_UNAUTHORIZED, reason="authentication required")
        return
    except HTTPException:
        await ws.close(code=CLOSE_UNAUTHORIZED, reason="invalid token")
        return
    except WebSocketDisconnect:
        return

    await ws.send_json(
        {
            "type": "ready",
            "user_id": str(principal.user.id),
            "device_id": str(principal.device_id) if principal.device_id else None,
        }
    )
    try:
        while True:
            try:
                msg = json.loads(await ws.receive_text())
            except json.JSONDecodeError:
                await ws.send_json({"type": "error", "code": "bad_json"})
                continue
            if not isinstance(msg, dict):
                await ws.send_json({"type": "error", "code": "bad_message"})
            elif msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
            else:
                await ws.send_json({"type": "error", "code": "unknown_type"})
    except WebSocketDisconnect:
        return
