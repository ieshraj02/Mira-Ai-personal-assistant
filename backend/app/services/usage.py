"""Model usage tracking and the measurements the router learns from."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Integer, and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.pricing import estimate_cost
from app.ai.router import ProviderStats
from app.models import Conversation, Message, ModelUsage


def record(
    session: AsyncSession,
    user_id: uuid.UUID,
    provider: str,
    model: str,
    latency_ms: int,
    category: str | None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    success: bool = True,
    error_kind: str | None = None,
    message_id: uuid.UUID | None = None,
) -> ModelUsage:
    row = ModelUsage(
        user_id=user_id,
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency_ms,
        estimated_cost=estimate_cost(model, input_tokens, output_tokens) if success else None,
        category=category,
        success=success,
        error_kind=error_kind,
        message_id=message_id,
    )
    session.add(row)
    return row


async def provider_stats(
    session: AsyncSession, user_id: uuid.UUID, category: str, window: timedelta = timedelta(hours=1)
) -> dict[str, ProviderStats]:
    """Recent reliability (all categories) plus feedback for this category, per provider."""
    since = datetime.now(UTC) - window
    stats: dict[str, ProviderStats] = {}
    rows = await session.execute(
        select(
            ModelUsage.provider,
            func.count(),
            func.sum(case((ModelUsage.success.is_(False), 1), else_=0)),
        )
        .where(ModelUsage.user_id == user_id, ModelUsage.timestamp >= since)
        .group_by(ModelUsage.provider)
    )
    for provider, calls, failures in rows:
        stats[provider] = ProviderStats(calls=calls, failures=int(failures or 0))
    fb = await session.execute(
        select(
            Message.provider,
            func.sum(case((Message.feedback == 1, 1), else_=0)),
            func.sum(case((Message.feedback == -1, 1), else_=0)),
        )
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Conversation.user_id == user_id,
            Message.feedback.isnot(None),
            Message.meta["route"]["category"].astext == category,
        )
        .group_by(Message.provider)
    )
    for provider, up, down in fb:
        s = stats.setdefault(provider, ProviderStats())
        s.up, s.down = int(up or 0), int(down or 0)
    return stats


async def summary(session: AsyncSession, user_id: uuid.UUID, days: int) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    q = (
        select(
            ModelUsage.provider,
            ModelUsage.model,
            func.count().label("requests"),
            func.sum(case((ModelUsage.success.is_(False), 1), else_=0)).label("errors"),
            func.sum(ModelUsage.input_tokens).label("input_tokens"),
            func.sum(ModelUsage.output_tokens).label("output_tokens"),
            func.avg(case((ModelUsage.success, ModelUsage.latency_ms))).label("avg_latency_ms"),
            func.sum(ModelUsage.estimated_cost).label("estimated_cost"),
            func.sum(
                case(
                    (and_(ModelUsage.success, ModelUsage.estimated_cost.is_(None)), 1), else_=0
                ).cast(Integer)
            ).label("unpriced"),
        )
        .where(ModelUsage.user_id == user_id, ModelUsage.timestamp >= since)
        .group_by(ModelUsage.provider, ModelUsage.model)
        .order_by(func.count().desc())
    )
    rows = []
    total = Decimal(0)
    for r in (await session.execute(q)).mappings():
        cost = r["estimated_cost"]
        total += cost or 0
        rows.append(
            {
                "provider": r["provider"],
                "model": r["model"],
                "requests": r["requests"],
                "errors": int(r["errors"] or 0),
                "input_tokens": int(r["input_tokens"] or 0),
                "output_tokens": int(r["output_tokens"] or 0),
                "avg_latency_ms": round(float(r["avg_latency_ms"]))
                if r["avg_latency_ms"]
                else None,
                "estimated_cost": float(cost) if cost is not None else None,
                "unpriced_requests": int(r["unpriced"] or 0),
            }
        )
    return {"days": days, "models": rows, "estimated_cost_total": float(total)}


async def history(session: AsyncSession, user_id: uuid.UUID, limit: int) -> list[dict]:
    rows = await session.scalars(
        select(ModelUsage)
        .where(ModelUsage.user_id == user_id)
        .order_by(ModelUsage.timestamp.desc())
        .limit(limit)
    )
    return [
        {
            "id": str(r.id),
            "timestamp": r.timestamp.isoformat(),
            "provider": r.provider,
            "model": r.model,
            "category": r.category,
            "success": r.success,
            "error_kind": r.error_kind,
            "latency_ms": r.latency_ms,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
            "estimated_cost": float(r.estimated_cost) if r.estimated_cost is not None else None,
            "message_id": str(r.message_id) if r.message_id else None,
        }
        for r in rows
    ]
