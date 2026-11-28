import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at_column

REMINDER_STATUSES = ("scheduled", "done", "missed", "cancelled")
REMINDER_REPEATS = ("daily", "weekdays", "weekly")
REMINDER_SOURCES = ("manual", "task")


class Reminder(Base):
    """A reminder kept by MIRA itself (no external account needed). Times are UTC."""

    __tablename__ = "reminders"
    __table_args__ = (
        CheckConstraint(f"status IN {REMINDER_STATUSES}", name="status_valid"),
        CheckConstraint(f"repeat IS NULL OR repeat IN {REMINDER_REPEATS}", name="repeat_valid"),
        CheckConstraint(f"source IN {REMINDER_SOURCES}", name="source_valid"),
        Index("ix_reminders_status_due_at", "status", "due_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(String(500), nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # IANA zone the user set it in, so "daily at 9" stays at 9 across daylight-saving changes.
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, server_default="UTC")
    repeat: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="scheduled")
    source: Mapped[str] = mapped_column(String(16), nullable=False, server_default="manual")
    fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the user dismissed the notification on any device.
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
