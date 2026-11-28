"""Long-term memory: save selectively, deduplicate, score, expire, retrieve semantically.

Separation of memory types:
- current conversation context: recent messages of the conversation (orchestrator history)
- short-term session memory: category "session", expires after SESSION_TTL
- long-term memory: preferences, projects, facts, plans, frequently used commands, style
- task history: the tasks table (Phase 6)
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.types import ChatMessage, Done, GenerateRequest, ProviderError
from app.memory.embeddings import Embedder
from app.models import Memory
from app.models.memory import MEMORY_CATEGORIES
from app.services import audit

SESSION_TTL = timedelta(hours=24)
DUPLICATE_DISTANCE = 0.08  # cosine distance under which two memories are the same fact
RELEVANT_DISTANCE = 0.55
MAX_RECALL = 6

EmbedderFor = Callable[[AsyncSession, uuid.UUID], Awaitable[Embedder | None]]

_EXPLICIT = re.compile(
    r"^\s*(?:hey\s+\w+[,!]?\s+)?(?:please\s+)?"
    r"(?:remember|note|don't forget)\s+(?:that\s+)?(.{3,500})$",
    re.I,
)
# Cheap gate before asking a model to extract memories: only first-person, durable-sounding text.
_WORTH_CHECKING = re.compile(
    r"\b(i am|i'm|i've|my|i prefer|i like|i love|i hate|i don't like|call me|i work|i live|"
    r"i'm working on|we're building|my project|from now on|always|never|usually|my name)\b",
    re.I,
)


def _active(now: datetime):
    return or_(Memory.expires_at.is_(None), Memory.expires_at > now)


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", "", text.lower()).split())


@dataclass
class Saved:
    memory: Memory
    merged: bool


async def save(
    session: AsyncSession,
    embedder: Embedder | None,
    user_id: uuid.UUID,
    content: str,
    category: str,
    importance: float = 0.5,
    ttl: timedelta | None = None,
    source: str = "manual",
    status: str = "active",
    source_message_id: uuid.UUID | None = None,
) -> Saved:
    if category not in MEMORY_CATEGORIES:
        raise ValueError(f"unknown category {category}")
    content = " ".join(content.split())[:1000]
    now = datetime.now(UTC)
    if category == "session" and ttl is None:
        ttl = SESSION_TTL
    vector = None
    if embedder is not None:
        try:
            vector = (await embedder.embed([content]))[0]
        except ProviderError:
            vector = None  # saved without a vector; re-embedded on a later recall
    if vector is not None and embedder is not None:
        dup = await session.execute(
            select(Memory, Memory.embedding.cosine_distance(vector).label("d"))
            .where(
                Memory.user_id == user_id,
                Memory.embedding_model == embedder.model,
                _active(now),
            )
            .order_by("d")
            .limit(1)
        )
        row = dup.first()
        if row is not None and row.d <= DUPLICATE_DISTANCE:
            return Saved(_merge(row.Memory, content, importance, ttl, vector, now), True)
    else:
        existing = await session.scalars(
            select(Memory).where(Memory.user_id == user_id, _active(now))
        )
        for m in existing:
            if _norm(m.content) == _norm(content):
                return Saved(_merge(m, content, importance, ttl, None, now), True)
    mem = Memory(
        user_id=user_id,
        category=category,
        content=content,
        importance=max(0.0, min(1.0, importance)),
        embedding=vector,
        embedding_model=embedder.model if embedder and vector is not None else None,
        expires_at=now + ttl if ttl else None,
        source=source,
        status=status,
        source_message_id=source_message_id,
    )
    session.add(mem)
    await session.flush()
    return Saved(mem, False)


def _merge(m: Memory, content: str, importance: float, ttl, vector, now) -> Memory:
    # Newer wording wins; repeated mentions make a memory more important.
    m.content = content
    m.importance = min(1.0, max(m.importance, importance) + 0.05)
    if vector is not None:
        m.embedding = vector
    if m.expires_at is not None:
        m.expires_at = now + ttl if ttl else None
    m.updated_at = now
    return m


async def recall(
    session: AsyncSession, embedder: Embedder | None, user_id: uuid.UUID, query: str
) -> list[Memory]:
    """Memories relevant to `query`, best first. Only active, unexpired memories are used."""
    now = datetime.now(UTC)
    base = select(Memory).where(Memory.user_id == user_id, Memory.status == "active", _active(now))
    picked: dict[uuid.UUID, tuple[float, Memory]] = {}
    qv = None
    if embedder is not None:
        await _reembed_stale(session, embedder, user_id)
        try:
            qv = (await embedder.embed([query], query=True))[0]
        except ProviderError:
            qv = None  # provider down: fall back to keyword search
    if qv is not None and embedder is not None:
        dist = Memory.embedding.cosine_distance(qv)
        rows = await session.execute(
            base.add_columns(dist.label("d"))
            .where(Memory.embedding_model == embedder.model)
            .order_by("d")
            .limit(20)
        )
        for m, d in rows:
            if d > RELEVANT_DISTANCE:
                continue
            age_days = (now - m.updated_at).total_seconds() / 86400
            recency = 1 / (1 + age_days / 30)
            picked[m.id] = ((1 - d) * 0.7 + m.importance * 0.2 + recency * 0.1, m)
    else:
        words = [w for w in _norm(query).split() if len(w) > 3][:8]
        if words:
            rows = await session.scalars(
                base.where(or_(*[Memory.content.ilike(f"%{w}%") for w in words])).limit(20)
            )
            for m in rows:
                picked[m.id] = (m.importance, m)
    # Core preferences and style always apply.
    core = await session.scalars(
        base.where(Memory.category.in_(("preference", "style")), Memory.importance >= 0.8)
        .order_by(Memory.importance.desc())
        .limit(3)
    )
    for m in core:
        picked.setdefault(m.id, (m.importance, m))
    ranked = sorted(picked.values(), key=lambda x: x[0], reverse=True)
    return [m for _, m in ranked[:MAX_RECALL]]


async def _reembed_stale(session: AsyncSession, embedder: Embedder, user_id: uuid.UUID) -> None:
    """After switching embedding provider, gradually re-embed old memories (50 per call)."""
    stale = (
        await session.scalars(
            select(Memory)
            .where(
                Memory.user_id == user_id,
                or_(Memory.embedding_model.is_(None), Memory.embedding_model != embedder.model),
            )
            .limit(50)
        )
    ).all()
    if not stale:
        return
    try:
        vectors = await embedder.embed([m.content for m in stale])
    except ProviderError:
        return
    for m, v in zip(stale, vectors, strict=True):
        m.embedding, m.embedding_model = v, embedder.model
    await session.flush()


# ---- deciding what to remember -----------------------------------------------------------------

EXTRACT_SYSTEM = """You decide what a personal assistant should remember long-term about its user.
From the user's latest message (and the assistant reply for context), extract only durable,
useful facts the user voluntarily shared about themselves: preferences, ongoing projects, plans,
frequently used commands, communication style, important personal context.
Do NOT extract: small talk, one-off questions, facts about the world, anything the assistant said,
secrets (passwords, keys, card numbers), or sensitive data (health, religion, sexuality,
political views) unless the user explicitly asked to remember it.
Return JSON only: {"memories": [{"content": "...", "category": one of
["preference","project","fact","plan","command","style","session"],
"importance": 0.0-1.0, "ttl_days": null or a number}]}. Write each memory as a short
third-person statement ("User prefers…"). Return {"memories": []} when nothing qualifies,
which is the usual case."""

_SECRETISH = re.compile(
    r"(sk-[A-Za-z0-9]|AIza[0-9A-Za-z_-]{10}|\b\d{13,19}\b|password\s*[:=])", re.I
)


def explicit_request(text: str) -> str | None:
    m = _EXPLICIT.match(text.strip())
    return m.group(1).strip().rstrip(".") if m else None


def worth_checking(text: str) -> bool:
    return bool(_WORTH_CHECKING.search(text)) and len(text) < 4000


def parse_extraction(raw: str) -> list[dict]:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            return []
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return []
    items = data.get("memories") if isinstance(data, dict) else None
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        content = str(it.get("content", "")).strip()
        cat = it.get("category")
        if not content or cat not in MEMORY_CATEGORIES or _SECRETISH.search(content):
            continue
        try:
            imp = float(it.get("importance", 0.5))
        except (TypeError, ValueError):
            imp = 0.5
        ttl = it.get("ttl_days")
        out.append(
            {
                "content": content[:500],
                "category": cat,
                "importance": max(0.0, min(1.0, imp)),
                "ttl_days": float(ttl) if isinstance(ttl, int | float) and ttl > 0 else None,
            }
        )
    return out[:5]


async def extract_with_model(provider, model: str, user_text: str, reply: str) -> list[dict]:
    req = GenerateRequest(
        model=model,
        system=EXTRACT_SYSTEM,
        messages=[
            ChatMessage(
                "user",
                f"User message:\n{user_text}\n\nAssistant reply (context only):\n{reply[:1500]}",
            )
        ],
        max_tokens=2000,
        effort="low",
    )
    text = ""
    async for ev in provider.stream(req):
        if isinstance(ev, Done):
            text = ev.completion.text
    return parse_extraction(text)


async def remember_from_turn(
    session: AsyncSession,
    embedder: Embedder | None,
    extractor,  # async (user_text, reply) -> list[dict] | None
    user_id: uuid.UUID,
    message_id: uuid.UUID,
    user_text: str,
    reply: str,
    confirm_first: bool,
) -> list[Memory]:
    status = "pending" if confirm_first else "active"
    saved: list[Memory] = []
    explicit = explicit_request(user_text)
    if explicit:
        s = await save(
            session,
            embedder,
            user_id,
            explicit,
            "fact",
            0.8,
            source="explicit",
            status="active",
            source_message_id=message_id,
        )
        saved.append(s.memory)
    elif extractor is not None and worth_checking(user_text):
        for item in await extractor(user_text, reply) or []:
            ttl = timedelta(days=item["ttl_days"]) if item["ttl_days"] else None
            s = await save(
                session,
                embedder,
                user_id,
                item["content"],
                item["category"],
                item["importance"],
                ttl,
                source="extracted",
                status=status,
                source_message_id=message_id,
            )
            saved.append(s.memory)
    if saved:
        audit.record(
            session, "memory.saved", f"{len(saved)} memory item(s) saved from conversation", user_id
        )
    await session.commit()
    return saved


async def count(session: AsyncSession, user_id: uuid.UUID) -> int:
    return (
        await session.scalar(
            select(func.count()).select_from(Memory).where(Memory.user_id == user_id)
        )
        or 0
    )


async def consolidate(
    session: AsyncSession, embedder: Embedder | None, user_id: uuid.UUID
) -> dict[str, int]:
    """Drop expired memories and fold near-duplicates into the more important copy."""
    now = datetime.now(UTC)
    expired = await session.execute(
        Memory.__table__.delete().where(
            Memory.user_id == user_id, Memory.expires_at.isnot(None), Memory.expires_at <= now
        )
    )
    if embedder is not None:
        await _reembed_stale(session, embedder, user_id)
    rows = (
        await session.scalars(
            select(Memory)
            .where(Memory.user_id == user_id)
            .order_by(Memory.importance.desc(), Memory.updated_at.desc())
            .limit(500)
        )
    ).all()
    removed: set[uuid.UUID] = set()
    merged = 0
    for keep in rows:
        if keep.id in removed:
            continue
        if keep.embedding is not None and embedder is not None:
            near = await session.execute(
                select(Memory.id).where(
                    Memory.user_id == user_id,
                    Memory.id != keep.id,
                    Memory.embedding_model == keep.embedding_model,
                    Memory.embedding.cosine_distance(keep.embedding) <= DUPLICATE_DISTANCE,
                )
            )
            dup_ids = {r for (r,) in near} - removed
        else:
            dup_ids = {
                m.id
                for m in rows
                if m.id != keep.id
                and m.id not in removed
                and _norm(m.content) == _norm(keep.content)
            }
        for other in rows:
            if other.id in dup_ids:
                keep.importance = min(1.0, max(keep.importance, other.importance) + 0.05)
                if keep.status == "pending" and other.status == "active":
                    keep.status = "active"
                await session.delete(other)
                removed.add(other.id)
                merged += 1
        if dup_ids:
            keep.source = "merged"
            keep.updated_at = now
    await session.flush()
    return {"expired": expired.rowcount or 0, "merged": merged}
