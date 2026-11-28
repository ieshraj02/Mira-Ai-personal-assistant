"""Per-user provider API keys: stored encrypted, verified against the provider when saved."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.factory import ProviderFactory
from app.ai.types import ProviderError
from app.core.crypto import SecretBox
from app.models import ApiKey
from app.models.settings import KEY_PROVIDERS
from app.schemas.settings import KeyOut
from app.services import audit


class KeyRejected(Exception):
    pass


def to_out(provider: str, row: ApiKey | None) -> KeyOut:
    if row is None:
        return KeyOut(provider=provider, configured=False)
    if provider == "picovoice":
        state = "not_applicable"
    elif row.verified_at and not row.last_error:
        state = "verified"
    elif row.last_error:
        state = "failed"
    else:
        state = "unverified"
    return KeyOut(
        provider=provider,
        configured=True,
        key_hint=row.key_hint,
        verified_at=row.verified_at,
        last_error=row.last_error,
        available_models=row.available_models or [],
        verification=state,
    )


async def list_keys(session: AsyncSession, user_id: uuid.UUID) -> list[KeyOut]:
    rows = {
        r.provider: r
        for r in await session.scalars(select(ApiKey).where(ApiKey.user_id == user_id))
    }
    return [to_out(p, rows.get(p)) for p in KEY_PROVIDERS]


async def get_secret(
    session: AsyncSession, box: SecretBox, user_id: uuid.UUID, provider: str
) -> str | None:
    row = await session.scalar(
        select(ApiKey).where(ApiKey.user_id == user_id, ApiKey.provider == provider)
    )
    if row is None:
        return None
    return box.decrypt(row.encrypted_key)["api_key"]


async def configured(session: AsyncSession, user_id: uuid.UUID) -> set[str]:
    return set(await session.scalars(select(ApiKey.provider).where(ApiKey.user_id == user_id)))


async def _verify(factory: ProviderFactory, provider: str, key: str, row: ApiKey) -> None:
    try:
        models = await factory.verify(provider, key)
    except ProviderError as exc:
        if exc.kind == "auth":
            raise KeyRejected(exc.message) from exc
        # Network trouble or rate limits: keep the key but record that it isn't verified.
        row.last_error = exc.message
        row.verified_at = None
        return
    row.last_error = None
    if models is not None:
        row.verified_at = datetime.now(UTC)
        row.available_models = sorted(models)


async def save_key(
    session: AsyncSession,
    box: SecretBox,
    factory: ProviderFactory,
    user_id: uuid.UUID,
    provider: str,
    key: str,
    device_id: uuid.UUID | None = None,
) -> KeyOut:
    row = await session.scalar(
        select(ApiKey).where(ApiKey.user_id == user_id, ApiKey.provider == provider)
    )
    candidate = row or ApiKey(user_id=user_id, provider=provider)
    candidate.encrypted_key = box.encrypt({"api_key": key})
    candidate.key_hint = key[-4:]
    candidate.available_models = []
    candidate.verified_at = None
    await _verify(factory, provider, key, candidate)  # raises KeyRejected: nothing saved
    if row is None:
        session.add(candidate)
    audit.record(session, "keys.saved", f"{provider} API key saved", user_id, device_id)
    await session.commit()
    return to_out(provider, candidate)


async def reverify(
    session: AsyncSession,
    box: SecretBox,
    factory: ProviderFactory,
    user_id: uuid.UUID,
    provider: str,
) -> KeyOut:
    row = await session.scalar(
        select(ApiKey).where(ApiKey.user_id == user_id, ApiKey.provider == provider)
    )
    if row is None:
        return to_out(provider, None)
    try:
        await _verify(factory, provider, box.decrypt(row.encrypted_key)["api_key"], row)
    except KeyRejected as exc:
        row.last_error = str(exc)
        row.verified_at = None
    await session.commit()
    return to_out(provider, row)


async def delete_key(
    session: AsyncSession, user_id: uuid.UUID, provider: str, device_id: uuid.UUID | None = None
) -> bool:
    row = await session.scalar(
        select(ApiKey).where(ApiKey.user_id == user_id, ApiKey.provider == provider)
    )
    if row is None:
        return False
    await session.delete(row)
    audit.record(session, "keys.deleted", f"{provider} API key removed", user_id, device_id)
    await session.commit()
    return True
