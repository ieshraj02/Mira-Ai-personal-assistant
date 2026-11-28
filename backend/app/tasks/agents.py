"""Connected desktop agents (one per computer) and request/response calls to them over the
realtime socket. The agent advertises its tools and allowlist in an "agent.hello" message."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any


class AgentUnavailable(Exception):
    pass


@dataclass
class AgentConn:
    user_id: uuid.UUID
    device_id: uuid.UUID | None
    name: str
    tools: list[str]
    info: dict
    send: Any  # async (dict) -> None
    pending: dict[str, asyncio.Future] = field(default_factory=dict)


class AgentHub:
    def __init__(self) -> None:
        self._agents: dict[uuid.UUID, list[AgentConn]] = {}

    def register(self, conn: AgentConn) -> None:
        self._agents.setdefault(conn.user_id, []).append(conn)

    def unregister(self, conn: AgentConn) -> None:
        conns = self._agents.get(conn.user_id, [])
        if conn in conns:
            conns.remove(conn)
        for fut in conn.pending.values():
            if not fut.done():
                fut.set_exception(AgentUnavailable("The computer agent disconnected."))

    def list(self, user_id: uuid.UUID) -> list[AgentConn]:
        return list(self._agents.get(user_id, []))

    def resolve(self, conn: AgentConn, msg: dict) -> None:
        fut = conn.pending.pop(str(msg.get("call_id")), None)
        if fut and not fut.done():
            fut.set_result(msg)

    async def call(self, user_id: uuid.UUID, tool: str, args: dict, timeout: float = 90) -> dict:
        conns = [c for c in self._agents.get(user_id, []) if tool in c.tools]
        if not conns:
            raise AgentUnavailable(
                "No MIRA desktop agent with this tool is connected. "
                "Start the agent on your computer."
            )
        conn = conns[-1]  # most recently connected
        call_id = uuid.uuid4().hex
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        conn.pending[call_id] = fut
        try:
            await conn.send({"type": "agent.call", "call_id": call_id, "tool": tool, "args": args})
            reply = await asyncio.wait_for(fut, timeout)
        except TimeoutError as exc:
            raise AgentUnavailable(
                f"The computer agent didn't answer within {int(timeout)} s."
            ) from exc
        finally:
            conn.pending.pop(call_id, None)
        return reply
