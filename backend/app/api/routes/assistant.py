"""Settings, API keys, capabilities, conversations and the model manager."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.ai.orchestrator import ChatError
from app.api.deps import PrincipalDep, SessionDep
from app.core.crypto import SecretBox
from app.memory.vault import VaultError
from app.models import Conversation, Message
from app.models.settings import KEY_PROVIDERS
from app.schemas.settings import Capability, KeyIn, KeyOut, SettingsOut, SettingsPatch
from app.services import capabilities, usage
from app.services import keys as key_service
from app.services import settings as settings_service
from app.voice import wakeword

router = APIRouter(tags=["assistant"])

Provider = Literal["anthropic", "gemini", "openai", "elevenlabs"]
assert set(KEY_PROVIDERS) == set(Provider.__args__)  # type: ignore[attr-defined]


# ---- settings -------------------------------------------------------------------------------


@router.get("/settings", response_model=SettingsOut)
async def get_settings(principal: PrincipalDep, session: SessionDep):
    out = await settings_service.load(session, principal.user.id)
    await session.commit()
    return out


@router.patch("/settings", response_model=SettingsOut)
async def patch_settings(
    body: SettingsPatch, request: Request, principal: PrincipalDep, session: SessionDep
):
    if body.privacy is not None and body.privacy.vault_enabled:
        try:
            directory = request.app.state.memory.vault_dir(
                body.privacy.vault_path, principal.user.id
            )
        except VaultError as exc:
            raise HTTPException(400, str(exc)) from exc
        body.privacy.vault_path = str(directory) if body.privacy.vault_path else None
    out = await settings_service.update(session, principal.user.id, body)
    if out.privacy.vault_enabled:
        request.app.state.memory.notify(principal.user.id)
    await request.app.state.hub.publish(principal.user.id, {"type": "sync", "entity": "settings"})
    return out


# ---- API keys -------------------------------------------------------------------------------


@router.get("/keys", response_model=list[KeyOut])
async def list_keys(principal: PrincipalDep, session: SessionDep):
    return await key_service.list_keys(session, principal.user.id)


@router.put("/keys/{provider}", response_model=KeyOut)
async def put_key(
    provider: Provider, body: KeyIn, request: Request, principal: PrincipalDep, session: SessionDep
):
    try:
        out = await key_service.save_key(
            session,
            SecretBox(request.app.state.settings),
            request.app.state.providers,
            principal.user.id,
            provider,
            body.api_key,
            principal.device_id,
        )
    except key_service.KeyRejected as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Key not saved: {exc}") from exc
    await request.app.state.hub.publish(principal.user.id, {"type": "sync", "entity": "keys"})
    return out


@router.post("/keys/{provider}/verify", response_model=KeyOut)
async def verify_key(
    provider: Provider, request: Request, principal: PrincipalDep, session: SessionDep
):
    return await key_service.reverify(
        session,
        SecretBox(request.app.state.settings),
        request.app.state.providers,
        principal.user.id,
        provider,
    )


@router.delete("/keys/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_key(
    provider: Provider, request: Request, principal: PrincipalDep, session: SessionDep
):
    if not await key_service.delete_key(session, principal.user.id, provider, principal.device_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No key stored for that provider.")
    await request.app.state.hub.publish(principal.user.id, {"type": "sync", "entity": "keys"})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/capabilities", response_model=list[Capability])
async def get_capabilities(request: Request, principal: PrincipalDep, session: SessionDep):
    return capabilities.compute(
        await key_service.configured(session, principal.user.id),
        wake_ready=wakeword.runtime_ready(request.app.state.settings),
        local_voice=request.app.state.local_voice.status(),
        connected=await request.app.state.integrations.connected(session, principal.user.id),
        local_brain=request.app.state.local_brain.status(),
    )


# ---- conversations --------------------------------------------------------------------------


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    updated_at: str


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    provider: str | None
    model: str | None
    meta: dict
    feedback: int | None
    created_at: str


def message_out(m: Message) -> MessageOut:
    return MessageOut(
        id=m.id,
        role=m.role,
        content=m.content,
        provider=m.provider,
        model=m.model,
        meta=m.meta or {},
        feedback=m.feedback,
        created_at=m.created_at.isoformat(),
    )


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=32_000)
    conversation_id: uuid.UUID | None = None
    mode: Literal["auto", "claude", "gemini"] | None = None
    voice: bool = False
    timezone: str | None = Field(None, max_length=64)


class FeedbackIn(BaseModel):
    value: Literal[1, -1, 0]


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    principal: PrincipalDep, session: SessionDep, limit: int = Query(50, ge=1, le=200)
):
    rows = await session.scalars(
        select(Conversation)
        .where(Conversation.user_id == principal.user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
    )
    return [
        ConversationOut(id=c.id, title=c.title, updated_at=c.updated_at.isoformat()) for c in rows
    ]


async def _owned(session, user_id, conversation_id) -> Conversation:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
    )
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    return conv


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def conversation_messages(
    conversation_id: uuid.UUID, principal: PrincipalDep, session: SessionDep
):
    await _owned(session, principal.user.id, conversation_id)
    rows = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at)
    )
    return [message_out(m) for m in rows]


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID, principal: PrincipalDep, session: SessionDep
):
    await _owned(session, principal.user.id, conversation_id)
    await session.execute(delete(Conversation).where(Conversation.id == conversation_id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/chat", response_model=MessageOut)
async def chat(body: ChatIn, request: Request, principal: PrincipalDep, session: SessionDep):
    """Non-streaming chat turn. Streaming clients use the WebSocket `chat` message instead."""
    try:
        msg = await request.app.state.orchestrator.run(
            session,
            principal.user.id,
            body.conversation_id,
            body.text,
            mode=body.mode,
            voice_mode=body.voice,
            timezone=body.timezone,
        )
    except ChatError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY if exc.errors else status.HTTP_400_BAD_REQUEST,
            detail=exc.message,
        ) from exc
    out = message_out(msg)
    out.meta = {**out.meta, "conversation_id": str(msg.conversation_id)}
    return out


@router.post("/messages/{message_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def feedback(
    message_id: uuid.UUID, body: FeedbackIn, principal: PrincipalDep, session: SessionDep
):
    msg = await session.scalar(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.id == message_id, Conversation.user_id == principal.user.id)
    )
    if msg is None or msg.role != "assistant":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    msg.feedback = body.value or None
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- model manager --------------------------------------------------------------------------


@router.get("/models/status")
async def models_status(request: Request, principal: PrincipalDep, session: SessionDep):
    prefs = await settings_service.load(session, principal.user.id)
    await session.commit()
    keys = {k.provider: k for k in await key_service.list_keys(session, principal.user.id)}
    cfg = request.app.state.settings
    stats = await usage.provider_stats(session, principal.user.id, "chat")
    out = []
    for provider, label, chosen, default in (
        ("anthropic", "Claude", prefs.models.claude_model, cfg.default_claude_model),
        ("gemini", "Gemini", prefs.models.gemini_model, cfg.default_gemini_model),
    ):
        k = keys[provider]
        model = chosen or default
        s = stats.get(provider)
        out.append(
            {
                "provider": provider,
                "label": label,
                "configured": k.configured,
                "verification": k.verification,
                "last_error": k.last_error,
                "model": model,
                "model_listed": (model in k.available_models) if k.available_models else None,
                "available_models": k.available_models,
                "recent_calls": s.calls if s else 0,
                "recent_error_rate": round(s.error_rate, 2) if s else 0.0,
                "status": (
                    "not_configured"
                    if not k.configured
                    else "degraded"
                    if s and s.calls >= 3 and s.error_rate >= 0.5
                    else "error"
                    if k.verification == "failed"
                    else "ok"
                ),
            }
        )
    return {"routing_mode": prefs.routing_mode, "providers": out}


@router.get("/models/usage")
async def models_usage(
    principal: PrincipalDep, session: SessionDep, days: int = Query(7, ge=1, le=365)
):
    return await usage.summary(session, principal.user.id, days)


@router.get("/models/history")
async def models_history(
    principal: PrincipalDep, session: SessionDep, limit: int = Query(50, ge=1, le=500)
):
    return await usage.history(session, principal.user.id, limit)
