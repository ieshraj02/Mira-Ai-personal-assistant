import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at_column

KEY_PROVIDERS = ("anthropic", "gemini", "openai", "picovoice", "elevenlabs")
ROUTING_MODES = ("auto", "claude", "gemini")


class UserSettings(Base):
    """Per-user assistant configuration. JSON columns are validated by app.schemas.settings."""

    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint(f"routing_mode IN {ROUTING_MODES}", name="routing_mode_valid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    assistant_name: Mapped[str] = mapped_column(String(40), nullable=False, server_default="MIRA")
    routing_mode: Mapped[str] = mapped_column(String(16), nullable=False, server_default="auto")
    persona: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    voice: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    wake: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    models: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    privacy: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ApiKey(Base):
    """A user's own API key for an AI/voice provider, encrypted with SecretBox (Fernet)."""

    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint(f"provider IN {KEY_PROVIDERS}", name="provider_valid"),
        UniqueConstraint("user_id", "provider", name="uq_api_keys_user_id_provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    encrypted_key: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    # Last 4 characters only, so the UI can show which key is stored.
    key_hint: Mapped[str] = mapped_column(String(8), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # Model IDs the provider reported for this key at verification time.
    available_models: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class VoicePack(Base):
    """An imported custom voice (see app.voice.packs for the format)."""

    __tablename__ = "voice_packs"
    __table_args__ = (
        CheckConstraint("engine IN ('piper', 'elevenlabs', 'openai_custom')", name="engine_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    engine: Mapped[str] = mapped_column(String(20), nullable=False)
    gender: Mapped[str] = mapped_column(String(12), nullable=False, server_default="unknown")
    manifest: Mapped[dict] = mapped_column(JSONB, nullable=False)
    storage_path: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(nullable=False, server_default="0")
    # Present when the pack imitates a real person: who consented and the importer's attestation.
    consent: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_column()


class WakeWord(Base):
    """A custom Porcupine keyword file (.ppn) trained for the assistant's name, per platform."""

    __tablename__ = "wake_words"
    __table_args__ = (
        CheckConstraint(
            "platform IN ('web', 'windows', 'android', 'ios', 'macos', 'linux')",
            name="platform_valid",
        ),
        UniqueConstraint("user_id", "platform", name="uq_wake_words_user_id_platform"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    phrase: Mapped[str] = mapped_column(String(60), nullable=False)
    platform: Mapped[str] = mapped_column(String(12), nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
