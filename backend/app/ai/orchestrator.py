"""Runs one conversational turn: route, call providers with fallback, track usage, persist."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.factory import ProviderFactory
from app.ai.router import RouteDecision, classify, decide
from app.ai.types import (
    ChatMessage,
    Completion,
    Done,
    GenerateRequest,
    ProviderError,
    TextDelta,
)
from app.core.config import Settings
from app.core.crypto import SecretBox
from app.models import Conversation, Message
from app.personality.engine import PromptContext, compose, untrusted
from app.services import keys as key_service
from app.services import settings as settings_service
from app.services import usage

Emit = Callable[[dict[str, Any]], Awaitable[None]]
MemoryHook = Callable[[AsyncSession, uuid.UUID, str], Awaitable[list[str]]]
AfterTurnHook = Callable[[AsyncSession, uuid.UUID, uuid.UUID, str, str], Awaitable[None]]

HISTORY_LIMIT = 24
PROVIDER_LABEL = {"anthropic": "Claude", "gemini": "Gemini", "local": "Built-in model"}

LOCAL_NOTE = (
    "You are running on MIRA's small built-in offline model because no Claude or Gemini key "
    "is set up. You have no web access and limited knowledge: keep answers short, say plainly "
    "when something is beyond you, and never invent live facts such as news, prices or weather."
)


async def _noop(_: dict[str, Any]) -> None:
    return None


class ChatError(Exception):
    def __init__(self, message: str, errors: list[dict[str, str]] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.errors = errors or []


class Orchestrator:
    def __init__(
        self,
        settings: Settings,
        factory: ProviderFactory,
        memory_hook: MemoryHook | None = None,
        after_turn: AfterTurnHook | None = None,
    ) -> None:
        self.settings = settings
        self.factory = factory
        self.box = SecretBox(settings)
        self.memory_hook = memory_hook
        self.after_turn = after_turn

    def _local_ready(self) -> bool:
        return bool(getattr(self.factory, "local_ready", lambda: False)())

    def _model_for(self, provider: str, prefs) -> str:
        if provider == "local":
            local = getattr(self.factory, "local", None)
            return local.model if local else "local"
        if provider == "anthropic":
            return prefs.claude_model or self.settings.default_claude_model
        return prefs.gemini_model or self.settings.default_gemini_model

    async def run(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
        text: str,
        *,
        mode: str | None = None,
        voice_mode: bool = False,
        timezone: str | None = None,
        emit: Emit = _noop,
    ) -> Message:
        conv = await self._conversation(session, user_id, conversation_id, text)
        session.add(Message(conversation_id=conv.id, role="user", content=text))
        conv.updated_at = datetime.now(UTC)
        await session.commit()
        await emit({"type": "conversation", "conversation_id": str(conv.id), "title": conv.title})

        prefs = await settings_service.load(session, user_id)
        keys = await key_service.configured(session, user_id)
        available = keys & {"anthropic", "gemini"}
        local_ok = self._local_ready()
        effective_mode = mode or prefs.routing_mode
        if not available:
            if not local_ok:
                raise ChatError(
                    "No AI is set up yet. Add a Gemini or Claude API key in Settings, or "
                    "install Ollama on the server for the free built-in model."
                )
            c = classify(text)
            decision = RouteDecision(
                "local",
                c.category,
                c.complexity,
                ["local"],
                web_search=False,
                collaborate=False,
                reasons=["no API keys: free built-in model"],
                limited="Answered by the free built-in model. Add a Gemini or Claude key for "
                "much better answers and live web search.",
            )
        else:
            classification_stats = await usage.provider_stats(session, user_id, "chat")
            decision = decide(text, effective_mode, available, classification_stats)
            if decision.category != "chat":
                decision = decide(
                    text,
                    effective_mode,
                    available,
                    await usage.provider_stats(session, user_id, decision.category),
                )
            if not decision.providers:
                wanted = "Claude" if effective_mode == "claude" else "Gemini"
                raise ChatError(
                    f"{wanted}-only mode is on, but no {wanted} key is configured. "
                    "Add the key in Settings or switch to automatic mode."
                )
            if local_ok and effective_mode == "auto":
                # Last resort if every cloud provider fails (offline, quota, bad key).
                decision.providers = [*decision.providers, "local"]
        await emit({"type": "route", **_route_public(decision)})

        history = await self._history(session, conv.id)
        memories: list[str] = []
        if self.memory_hook and prefs.privacy.memory_enabled:
            try:
                memories = await self.memory_hook(session, user_id, text)
            except Exception:  # noqa: BLE001 - answer without memories rather than fail
                await session.rollback()
        system = compose(
            prefs.assistant_name,
            prefs.persona,
            PromptContext(
                now=datetime.now(UTC),
                timezone=timezone,
                voice_mode=voice_mode,
                memories=memories,
                capabilities_note=LOCAL_NOTE if decision.mode == "local" else decision.limited,
            ),
        )

        meta: dict[str, Any] = {"route": _route_public(decision), "attempts": []}
        if memories:
            meta["memories_used"] = len(memories)
        secrets = {
            p: await key_service.get_secret(session, self.box, user_id, p) for p in available
        }
        secrets["local"] = ""

        if decision.collaborate:
            research = await self._gather(
                session, user_id, decision, secrets, prefs, text, emit, meta
            )
            if research is not None:
                system += "\n\nResearch gathered for this request (Gemini with Google Search):\n"
                system += untrusted("web_research", research.text)
                if research.citations:
                    system += "\nSources:\n" + "\n".join(
                        f"[{i + 1}] {c.title or c.url} - {c.url}"
                        for i, c in enumerate(research.citations)
                    )
                system += (
                    "\nSynthesise a coherent answer from this research. Cite sources as [n] "
                    "using only the numbers listed above. If the research doesn't support a "
                    "claim, say so rather than filling gaps."
                )
                meta["citations"] = [asdict(c) for c in research.citations]
                meta["search_queries"] = research.search_queries
                providers = ["anthropic"]
            else:
                providers = decision.providers
        else:
            providers = decision.providers

        errors: list[dict[str, str]] = []
        for i, provider in enumerate(providers):
            req = GenerateRequest(
                model=self._model_for(provider, prefs.models),
                system=system,
                messages=history,
                web_search=decision.web_search and provider == "gemini",
                effort="high" if decision.complexity >= 0.7 else "medium",
                max_tokens=2000 if voice_mode else 16000,
            )
            started = time.monotonic()
            parts: list[str] = []
            try:
                completion = await self._stream(provider, secrets[provider], req, parts, emit)
            except ProviderError as exc:
                latency = int((time.monotonic() - started) * 1000)
                usage.record(
                    session,
                    user_id,
                    provider,
                    req.model,
                    latency,
                    decision.category,
                    success=False,
                    error_kind=exc.kind,
                )
                errors.append({"provider": provider, "kind": exc.kind, "message": exc.message})
                meta["attempts"].append({"provider": provider, "error": exc.kind})
                await session.commit()
                if parts:
                    await emit({"type": "reset", "reason": "provider_failed"})
                nxt = providers[i + 1] if i + 1 < len(providers) else None
                if exc.can_fallback and nxt:
                    await emit(
                        {
                            "type": "fallback",
                            "from": provider,
                            "to": nxt,
                            "reason": exc.message,
                        }
                    )
                    meta["fallback_from"] = provider
                    continue
                break
            except asyncio.CancelledError:
                # Interrupted by the user: keep what was said so far, marked as interrupted.
                latency = int((time.monotonic() - started) * 1000)
                partial = "".join(parts)
                meta["interrupted"] = True
                msg = Message(
                    conversation_id=conv.id,
                    role="assistant",
                    content=partial or "(interrupted)",
                    provider=provider,
                    model=req.model,
                    meta=meta,
                )
                session.add(msg)
                usage.record(
                    session,
                    user_id,
                    provider,
                    req.model,
                    latency,
                    decision.category,
                    success=False,
                    error_kind="interrupted",
                )
                await asyncio.shield(session.commit())
                raise
            latency = int((time.monotonic() - started) * 1000)
            if completion.citations:
                meta["citations"] = [asdict(c) for c in completion.citations]
                meta["search_queries"] = completion.search_queries
            meta["usage"] = {
                "input_tokens": completion.input_tokens,
                "output_tokens": completion.output_tokens,
                "latency_ms": latency,
            }
            msg = Message(
                conversation_id=conv.id,
                role="assistant",
                content=completion.text,
                provider=provider,
                model=completion.model,
                meta=meta,
            )
            session.add(msg)
            await session.flush()
            usage.record(
                session,
                user_id,
                provider,
                completion.model,
                latency,
                decision.category,
                completion.input_tokens,
                completion.output_tokens,
                message_id=msg.id,
            )
            conv.updated_at = datetime.now(UTC)
            await session.commit()
            if self.after_turn:
                try:
                    await self.after_turn(session, user_id, msg.id, text, completion.text)
                except Exception:  # noqa: BLE001 - memory extraction must never break chat
                    await session.rollback()
            return msg

        summary = "; ".join(
            f"{PROVIDER_LABEL.get(e['provider'], e['provider'])}: {e['message']}" for e in errors
        )
        raise ChatError(f"I couldn't get an answer. {summary}", errors)

    async def _stream(
        self, provider: str, key: str, req: GenerateRequest, parts: list[str], emit: Emit
    ) -> Completion:
        client = self.factory.chat(provider, key)
        completion: Completion | None = None
        async for ev in client.stream(req):
            if isinstance(ev, TextDelta):
                parts.append(ev.text)
                await emit({"type": "delta", "text": ev.text})
            elif isinstance(ev, Done):
                completion = ev.completion
        if completion is None:
            raise ProviderError(provider, "unavailable", "stream ended without a final message")
        return completion

    async def _gather(self, session, user_id, decision, secrets, prefs, text, emit, meta):
        await emit({"type": "status", "text": "Researching with Google Search…"})
        req = GenerateRequest(
            model=self._model_for("gemini", prefs.models),
            system=(
                "You are a research assistant. Use Google Search to gather current, relevant "
                "facts, figures and viewpoints for the user's request. Report findings "
                "factually and concisely, noting dates and disagreements. Do not write the "
                "final answer."
            ),
            messages=[ChatMessage("user", text)],
            web_search=True,
            max_tokens=4000,
        )
        started = time.monotonic()
        try:
            completion = await self._stream("gemini", secrets["gemini"], req, [], _noop)
        except ProviderError as exc:
            usage.record(
                session,
                user_id,
                "gemini",
                req.model,
                int((time.monotonic() - started) * 1000),
                decision.category,
                success=False,
                error_kind=exc.kind,
            )
            meta["attempts"].append({"provider": "gemini", "stage": "research", "error": exc.kind})
            await session.commit()
            await emit({"type": "status", "text": "Web research failed; answering without it."})
            return None
        usage.record(
            session,
            user_id,
            "gemini",
            completion.model,
            int((time.monotonic() - started) * 1000),
            decision.category,
            completion.input_tokens,
            completion.output_tokens,
        )
        meta["research"] = {"provider": "gemini", "model": completion.model}
        await session.commit()
        return completion

    async def _conversation(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
        text: str,
    ) -> Conversation:
        if conversation_id:
            conv = await session.scalar(
                select(Conversation).where(
                    Conversation.id == conversation_id, Conversation.user_id == user_id
                )
            )
            if conv is None:
                raise ChatError("Conversation not found.")
            return conv
        title = " ".join(text.split())[:60] or "New conversation"
        conv = Conversation(user_id=user_id, title=title)
        session.add(conv)
        await session.flush()
        return conv

    async def _history(
        self, session: AsyncSession, conversation_id: uuid.UUID
    ) -> list[ChatMessage]:
        rows = (
            await session.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.role.in_(("user", "assistant")),
                )
                .order_by(Message.created_at.desc())
                .limit(HISTORY_LIMIT)
            )
        ).all()
        out: list[ChatMessage] = []
        for m in reversed(rows):
            if out and out[-1].role == m.role:
                out[-1] = ChatMessage(m.role, out[-1].content + "\n\n" + m.content)  # type: ignore[arg-type]
            else:
                out.append(ChatMessage(m.role, m.content))  # type: ignore[arg-type]
        while out and out[0].role != "user":
            out.pop(0)
        return out


def _route_public(d: RouteDecision) -> dict[str, Any]:
    return {
        "mode": d.mode,
        "category": d.category,
        "complexity": d.complexity,
        "providers": d.providers,
        "web_search": d.web_search,
        "collaborate": d.collaborate,
        "reasons": d.reasons,
        "limited": d.limited,
    }
