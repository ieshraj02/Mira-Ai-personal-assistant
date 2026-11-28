import uuid

from sqlalchemy import CheckConstraint, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

CONNECTION_STATUSES = ("disconnected", "connected", "error", "expired")


class Integration(Base):
    __tablename__ = "integrations"
    __table_args__ = (
        CheckConstraint(f"connection_status IN {CONNECTION_STATUSES}", name="status_valid"),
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
