import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UserSettings
from app.schemas.settings import (
    ModelPrefs,
    Persona,
    PrivacyPrefs,
    SettingsOut,
    SettingsPatch,
    VoicePrefs,
    WakePrefs,
)


async def get_or_create(session: AsyncSession, user_id: uuid.UUID) -> UserSettings:
    row = await session.get(UserSettings, user_id)
    if row is None:
        row = UserSettings(
            user_id=user_id,
            assistant_name="MIRA",
            routing_mode="auto",
            persona=Persona().model_dump(),
            voice=VoicePrefs().model_dump(),
            wake=WakePrefs().model_dump(),
            models=ModelPrefs().model_dump(),
            privacy=PrivacyPrefs().model_dump(),
        )
        session.add(row)
        await session.flush()
    return row


def to_out(row: UserSettings) -> SettingsOut:
    # Model validation fills defaults for fields added after the row was written.
    return SettingsOut(
        assistant_name=row.assistant_name,
        routing_mode=row.routing_mode,  # type: ignore[arg-type]
        persona=Persona.model_validate(row.persona or {}),
        voice=VoicePrefs.model_validate(row.voice or {}),
        wake=WakePrefs.model_validate(row.wake or {}),
        models=ModelPrefs.model_validate(row.models or {}),
        privacy=PrivacyPrefs.model_validate(row.privacy or {}),
        updated_at=row.updated_at,
    )


async def load(session: AsyncSession, user_id: uuid.UUID) -> SettingsOut:
    return to_out(await get_or_create(session, user_id))


async def update(session: AsyncSession, user_id: uuid.UUID, patch: SettingsPatch) -> SettingsOut:
    row = await get_or_create(session, user_id)
    data = patch.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is not None:
            setattr(row, key, value)
    await session.commit()
    await session.refresh(row)
    return to_out(row)
