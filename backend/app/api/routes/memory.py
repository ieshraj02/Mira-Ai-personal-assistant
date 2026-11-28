"""Memory management: view, search, add, edit, approve, delete, export and consolidate."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select

from app.ai.types import ProviderError
from app.api.deps import PrincipalDep, SessionDep
from app.memory import service, vault
from app.models import Memory
from app.services import audit
from app.services import settings as settings_service

router = APIRouter(prefix="/memories", tags=["memory"])

Category = Literal["preference", "project", "fact", "plan", "command", "style", "session"]


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    content: str
    importance: float
    status: str
    source: str
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None
    source_message_id: uuid.UUID | None
    has_embedding: bool = False


class MemoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=2, max_length=1000)
    category: Category = "fact"
    importance: float = Field(0.6, ge=0, le=1)
    ttl_days: float | None = Field(None, gt=0, le=3650)


class MemoryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(None, min_length=2, max_length=1000)
    category: Category | None = None
    importance: float | None = Field(None, ge=0, le=1)
    ttl_days: float | None = Field(None, gt=0, le=3650)
    clear_expiry: bool = False


def _out(m: Memory) -> MemoryOut:
    out = MemoryOut.model_validate(m)
    out.has_embedding = m.embedding is not None
    return out


async def _get(session, user_id: uuid.UUID, memory_id: uuid.UUID) -> Memory:
    m = await session.scalar(
        select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id)
    )
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Memory not found.")
    return m


async def _sync(request: Request, user_id: uuid.UUID) -> None:
    await request.app.state.hub.publish(user_id, {"type": "sync", "entity": "memories"})
    request.app.state.memory.notify(user_id)


# ---- Obsidian vault -------------------------------------------------------------------------


@router.get("/vault")
async def vault_status(request: Request, principal: PrincipalDep, session: SessionDep):
    prefs = await settings_service.load(session, principal.user.id)
    rt = request.app.state.memory
    out = {
        "enabled": prefs.privacy.vault_enabled,
        "path": None,
        "roots": [str(r) for r in rt.settings.vault_root_list],
        "status": rt.vault_status.get(principal.user.id),
        "error": None,
    }
    try:
        out["path"] = str(rt.vault_dir(prefs.privacy.vault_path, principal.user.id))
    except vault.VaultError as exc:
        out["error"] = str(exc)
    await session.commit()
    return out


@router.post("/vault/sync")
async def vault_sync(request: Request, principal: PrincipalDep):
    try:
        result = await request.app.state.memory.sync_vault(principal.user.id)
    except (vault.VaultError, OSError) as exc:
        raise HTTPException(400, f"Vault sync failed: {exc}") from exc
    if result is None:
        raise HTTPException(400, "Turn on the Obsidian vault in Settings first.")
    if result.changed():
        await request.app.state.hub.publish(
            principal.user.id, {"type": "sync", "entity": "memories"}
        )
    return result.__dict__


@router.get("", response_model=list[MemoryOut])
async def list_memories(
    principal: PrincipalDep,
    session: SessionDep,
    q: str | None = Query(None, max_length=200),
    category: Category | None = None,
    state: Literal["active", "pending"] | None = Query(None, alias="status"),
    limit: int = Query(200, ge=1, le=500),
):
    now = datetime.now(UTC)
    stmt = select(Memory).where(Memory.user_id == principal.user.id, service._active(now))
    if q:
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(Memory.content.ilike(pattern, escape="\\"))
    if category:
        stmt = stmt.where(Memory.category == category)
    if state:
        stmt = stmt.where(Memory.status == state)
    rows = await session.scalars(stmt.order_by(Memory.updated_at.desc()).limit(limit))
    return [_out(m) for m in rows]


@router.get("/search", response_model=list[MemoryOut])
async def semantic_search(
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
    q: str = Query(..., min_length=2),
):
    """The same retrieval the assistant uses when answering, so users can see what it'd recall."""
    embedder = await request.app.state.memory.embedder_for(session, principal.user.id)
    rows = await service.recall(session, embedder, principal.user.id, q)
    await session.commit()
    return [_out(m) for m in rows]


@router.post("", response_model=MemoryOut, status_code=201)
async def add_memory(
    body: MemoryIn, request: Request, principal: PrincipalDep, session: SessionDep
):
    embedder = await request.app.state.memory.embedder_for(session, principal.user.id)
    saved = await service.save(
        session,
        embedder,
        principal.user.id,
        body.content,
        body.category,
        body.importance,
        timedelta(days=body.ttl_days) if body.ttl_days else None,
        source="manual",
    )
    audit.record(session, "memory.added", "Memory added manually", principal.user.id)
    await session.commit()
    await session.refresh(saved.memory)
    await _sync(request, principal.user.id)
    return _out(saved.memory)


@router.patch("/{memory_id}", response_model=MemoryOut)
async def edit_memory(
    memory_id: uuid.UUID,
    body: MemoryPatch,
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
):
    m = await _get(session, principal.user.id, memory_id)
    now = datetime.now(UTC)
    if body.content is not None and body.content != m.content:
        m.content = " ".join(body.content.split())
        embedder = await request.app.state.memory.embedder_for(session, principal.user.id)
        m.embedding, m.embedding_model = None, None
        if embedder is not None:
            try:
                m.embedding = (await embedder.embed([m.content]))[0]
                m.embedding_model = embedder.model
            except ProviderError:
                m.embedding, m.embedding_model = None, None  # re-embedded on the next recall
    if body.category is not None:
        m.category = body.category
    if body.importance is not None:
        m.importance = body.importance
    if body.clear_expiry:
        m.expires_at = None
    elif body.ttl_days is not None:
        m.expires_at = now + timedelta(days=body.ttl_days)
    m.updated_at = now
    audit.record(session, "memory.edited", "Memory edited", principal.user.id)
    await session.commit()
    await session.refresh(m)
    await _sync(request, principal.user.id)
    return _out(m)


@router.post("/{memory_id}/approve", response_model=MemoryOut)
async def approve_memory(
    memory_id: uuid.UUID, request: Request, principal: PrincipalDep, session: SessionDep
):
    m = await _get(session, principal.user.id, memory_id)
    m.status = "active"
    audit.record(session, "memory.approved", "Suggested memory approved", principal.user.id)
    await session.commit()
    await session.refresh(m)
    await _sync(request, principal.user.id)
    return _out(m)


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(
    memory_id: uuid.UUID, request: Request, principal: PrincipalDep, session: SessionDep
):
    m = await _get(session, principal.user.id, memory_id)
    await session.delete(m)
    audit.record(session, "memory.deleted", "Memory deleted", principal.user.id)
    await session.commit()
    await _sync(request, principal.user.id)
    return Response(status_code=204)


@router.delete("", status_code=200)
async def delete_all(
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
    confirm: str = Query(..., description='Must be "delete-all-memories".'),
):
    if confirm != "delete-all-memories":
        raise HTTPException(400, "Pass confirm=delete-all-memories to delete every memory.")
    res = await session.execute(delete(Memory).where(Memory.user_id == principal.user.id))
    audit.record(
        session, "memory.deleted_all", f"All memories deleted ({res.rowcount})", principal.user.id
    )
    await session.commit()
    await _sync(request, principal.user.id)
    return {"deleted": res.rowcount}


@router.post("/consolidate")
async def consolidate(request: Request, principal: PrincipalDep, session: SessionDep):
    embedder = await request.app.state.memory.embedder_for(session, principal.user.id)
    result = await service.consolidate(session, embedder, principal.user.id)
    audit.record(
        session,
        "memory.consolidated",
        f"Memories consolidated: {result['merged']} merged, {result['expired']} expired removed",
        principal.user.id,
    )
    await session.commit()
    await _sync(request, principal.user.id)
    return result


@router.get("/export")
async def export(principal: PrincipalDep, session: SessionDep):
    rows = await session.scalars(
        select(Memory).where(Memory.user_id == principal.user.id).order_by(Memory.created_at)
    )
    return {
        "format": "mira-memories/1",
        "exported_at": datetime.now(UTC).isoformat(),
        "memories": [
            _out(m).model_dump(mode="json", exclude={"has_embedding", "source_message_id"})
            for m in rows
        ],
    }
