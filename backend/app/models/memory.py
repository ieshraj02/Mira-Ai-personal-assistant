import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at_column

# Fixed by migration 0001. Changing it requires a migration and re-embedding all memories.
EMBEDDING_DIMENSIONS = 1536

MEMORY_CATEGORIES = ("preference", "project", "fact", "plan", "command", "style", "session")


class Memory(Base):
    __tablename__ = "memories"
    __table_args__ = (
        CheckConstraint(f"category IN {MEMORY_CATEGORIES}", name="category_valid"),
        CheckConstraint("importance >= 0 AND importance <= 1", name="importance_range"),
        CheckConstraint("status IN ('active', 'pending')", name="status_valid"),
        CheckConstraint(
            "source IN ('explicit', 'extracted', 'manual', 'merged')", name="source_valid"
        ),
        Index("ix_memories_user_id_category", "user_id", "category"),
        Index("ix_memories_expires_at", "expires_at", postgresql_where="expires_at IS NOT NULL"),
        Index(
            "ix_memories_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Nullable so a memory can be saved before an embedding provider is configured.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    importance: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.5")
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # active: used in answers. pending: awaiting the user's approval (privacy setting).
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="active")
    # explicit ("remember that…"), extracted (by the model), manual (added in the UI), merged.
    source: Mapped[str] = mapped_column(String(12), nullable=False, server_default="manual")
    # Embeddings from different models aren't comparable; only same-model vectors are searched.
    embedding_model: Mapped[str | None] = mapped_column(String(100))
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
