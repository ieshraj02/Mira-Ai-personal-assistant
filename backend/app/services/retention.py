"""Retention policies. Run periodically (e.g. daily) via `python -m app.cli purge`."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import AuditEvent, Memory, ModelUsage, RefreshToken


@dataclass
class PurgeResult:
    memories: int
    refresh_tokens: int
    audit_events: int
    model_usage: int


async def purge_expired(session: AsyncSession, settings: Settings) -> PurgeResult:
    now = datetime.now(UTC)
    mem = await session.execute(
        delete(Memory).where(Memory.expires_at.isnot(None), Memory.expires_at <= now)
    )
    tok = await session.execute(delete(RefreshToken).where(RefreshToken.expires_at <= now))
    aud = mu = 0
    if settings.audit_retention_days > 0:
        cutoff = now - timedelta(days=settings.audit_retention_days)
        aud = (
            await session.execute(delete(AuditEvent).where(AuditEvent.timestamp < cutoff))
        ).rowcount
    if settings.model_usage_retention_days > 0:
        cutoff = now - timedelta(days=settings.model_usage_retention_days)
        mu = (
            await session.execute(delete(ModelUsage).where(ModelUsage.timestamp < cutoff))
        ).rowcount
    await session.commit()
    return PurgeResult(mem.rowcount, tok.rowcount, aud, mu)
