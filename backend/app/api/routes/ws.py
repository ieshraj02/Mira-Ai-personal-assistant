"""Authenticated realtime channel shared by all clients.

Protocol (JSON text frames):
  1. Client connects to /ws and, within AUTH_TIMEOUT seconds, sends
     {"type": "auth", "token": "<access token>"}. Tokens are not accepted in the URL so they
     don't end up in proxy or server logs.
  2. Server replies {"type": "ready", "user_id": ..., "device_id": ...} or closes with 4401.
  3. Client messages:
       {"type": "ping"}                                   -> {"type": "pong"}
       {"type": "chat", "request_id", "text", "conversation_id"?, "mode"?, "voice"?, "timezone"?}
            -> streamed {"type": "route"|"status"|"delta"|"reset"|"fallback"|"conversation", ...}
               then {"type": "done", "message": {...}} or {"type": "error", "message": ...}
               (every event carries the request_id)
       {"type": "cancel", "request_id"}                   -> stops generation ("interrupt")
     Desktop agent (MIRA agent on the user's computer):
       {"type": "agent.hello", "name", "tools": [...], "info": {...}} -> {"type": "agent.ready"}
       server -> agent {"type": "agent.call", "call_id", "tool", "args"}
       agent -> server {"type": "agent.result", "call_id", "ok", "result"? , "error"?}
  4. Server push to all of a user's devices (cross-device sync):
       {"type": "sync", "entity": "conversation"|"settings"|"memory"|"task"|..., "id": ...}
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections import defaultdict

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.ai.orchestrator import ChatError
from app.api.deps import authenticate_token
from app.tasks.agents import AgentConn

router = APIRouter()

AUTH_TIMEOUT = 5.0
CLOSE_UNAUTHORIZED = 4401
CLOSE_PROTOCOL = 4400


class Hub:
    """In-process fan-out of sync events to a user's connected devices.

    For more than one backend worker, back this with Redis pub/sub (same interface).
    """

    def __init__(self) -> None:
        self._conns: dict[uuid.UUID, set[WebSocket]] = defaultdict(set)

    def add(self, user_id: uuid.UUID, ws: WebSocket) -> None:
        self._conns[user_id].add(ws)

    def remove(self, user_id: uuid.UUID, ws: WebSocket) -> None:
        self._conns[user_id].discard(ws)

    def connected(self, user_id: uuid.UUID) -> int:
        return len(self._conns.get(user_id, ()))

    async def publish(
        self, user_id: uuid.UUID, event: dict, exclude: WebSocket | None = None
    ) -> None:
        for ws in list(self._conns.get(user_id, ())):
            if ws is exclude:
                continue
            try:
                await ws.send_json(event)
            except Exception:  # noqa: BLE001 - dead socket; it will be removed on disconnect
                self.remove(user_id, ws)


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

    user_id = principal.user.id
    hub: Hub = app.state.hub
    hub.add(user_id, ws)
    send_lock = asyncio.Lock()
    tasks: dict[str, asyncio.Task] = {}
    agent: AgentConn | None = None

    async def send(event: dict) -> None:
        async with send_lock:
            await ws.send_json(event)

    async def run_chat(rid: str, m: dict) -> None:
        async def emit(event: dict) -> None:
            await send({**event, "request_id": rid})

        try:
            conv_id = uuid.UUID(m["conversation_id"]) if m.get("conversation_id") else None
            async with app.state.sessionmaker() as session:
                result = await app.state.orchestrator.run(
                    session,
                    user_id,
                    conv_id,
                    str(m.get("text", ""))[:32_000],
                    mode=m.get("mode") if m.get("mode") in ("auto", "claude", "gemini") else None,
                    voice_mode=bool(m.get("voice")),
                    timezone=str(m["timezone"])[:64] if m.get("timezone") else None,
                    emit=emit,
                )
                from app.api.routes.assistant import message_out

                out = message_out(result).model_dump(mode="json")
                out["conversation_id"] = str(result.conversation_id)
            await emit({"type": "done", "message": out})
            await hub.publish(
                user_id,
                {"type": "sync", "entity": "conversation", "id": out["conversation_id"]},
                exclude=ws,
            )
        except asyncio.CancelledError:
            await emit({"type": "cancelled"})
            raise
        except ChatError as exc:
            await emit({"type": "error", "message": exc.message, "errors": exc.errors})
        except (ValueError, KeyError):
            await emit({"type": "error", "message": "Invalid chat request."})
        except Exception:  # noqa: BLE001
            app.state.log.exception("chat failed")
            await emit({"type": "error", "message": "Something went wrong on the server."})
        finally:
            tasks.pop(rid, None)

    await send(
        {
            "type": "ready",
            "user_id": str(user_id),
            "device_id": str(principal.device_id) if principal.device_id else None,
        }
    )
    try:
        while True:
            try:
                m = json.loads(await ws.receive_text())
            except json.JSONDecodeError:
                await send({"type": "error", "code": "bad_json"})
                continue
            if not isinstance(m, dict):
                await send({"type": "error", "code": "bad_message"})
                continue
            kind = m.get("type")
            if kind == "ping":
                await send({"type": "pong"})
            elif kind == "chat":
                rid = str(m.get("request_id") or uuid.uuid4().hex)[:64]
                if rid in tasks:
                    await send({"type": "error", "code": "duplicate_request", "request_id": rid})
                    continue
                tasks[rid] = asyncio.create_task(run_chat(rid, m))
            elif kind == "cancel":
                t = tasks.get(str(m.get("request_id")))
                if t:
                    t.cancel()
            elif kind == "agent.hello" and agent is None:
                tools = [str(t)[:64] for t in m.get("tools", []) if isinstance(t, str)][:50]
                info = m.get("info") if isinstance(m.get("info"), dict) else {}
                agent = AgentConn(
                    user_id=user_id,
                    device_id=principal.device_id,
                    name=str(m.get("name") or "Computer")[:100],
                    tools=tools,
                    info=json.loads(json.dumps(info)[:20_000])
                    if len(json.dumps(info)) < 20_000
                    else {},
                    send=send,
                )
                app.state.agents.register(agent)
                await send({"type": "agent.ready"})
                await hub.publish(user_id, {"type": "sync", "entity": "agents"}, exclude=ws)
            elif kind == "agent.result" and agent is not None:
                app.state.agents.resolve(agent, m)
            else:
                await send({"type": "error", "code": "unknown_type"})
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(user_id, ws)
        if agent is not None:
            app.state.agents.unregister(agent)
            await hub.publish(user_id, {"type": "sync", "entity": "agents"})
        for t in tasks.values():
            t.cancel()
