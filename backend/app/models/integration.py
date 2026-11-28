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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at_column

CONNECTION_STATUSES = ("disconnected", "connected", "error", "expired")
INTEGRATION_PROVIDERS = ("google", "microsoft")


class Integration(Base):
    """A user's connection to Google or Microsoft (calendar and mail).

    The user brings their own OAuth client (client ID and secret from their Google Cloud or
    Microsoft Entra app). Client secret and tokens live only in `encrypted_credentials`.
    """

    __tablename__ = "integrations"
    __table_args__ = (
        CheckConstraint(f"connection_status IN {CONNECTION_STATUSES}", name="status_valid"),
        CheckConstraint(f"provider IN {INTEGRATION_PROVIDERS}", name="provider_valid"),
        UniqueConstraint("user_id", "provider", name="uq_integrations_user_id_provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    connection_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="disconnected"
    )
    # Fernet ciphertext (see app.core.crypto.SecretBox). Never plaintext.
    encrypted_credentials: Mapped[bytes | None] = mapped_column(LargeBinary)
    # Signed-in account shown in the UI (an email address), and the scopes actually granted.
    account: Mapped[str | None] = mapped_column(String(320))
    scopes: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    # sha256 of the OAuth `state` of a sign-in in progress, so the callback finds its user.
    oauth_state_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
