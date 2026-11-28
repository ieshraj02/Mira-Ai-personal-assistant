import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at_column

# requested -> (awaiting_approval ->) running -> completed | failed; cancelled at any point.
TASK_STATUSES = ("requested", "awaiting_approval", "running", "completed", "failed", "cancelled")
APPROVAL_STATUSES = ("pending", "approved", "denied", "expired")
STEP_STATUSES = (
    "queued",
    "pending_approval",
    "running",
    "succeeded",
    "failed",
    "declined",
    "skipped",
)
RISK_LEVELS = ("read", "write", "consequential")


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(f"status IN {TASK_STATUSES}", name="status_valid"),
        CheckConstraint(
            "(status IN ('completed','failed','cancelled')) = (completed_at IS NOT NULL)",
            name="completed_at_matches_status",
        ),
        Index("ix_tasks_user_id_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    task_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="requested")
    # Client-supplied key so retries of the same request don't execute twice.
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    # Model transcript, pending tool calls, final answer and summary (see app.tasks.engine).
    execution_result: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index(
    "uq_tasks_user_id_idempotency_key",
    Task.user_id,
    Task.idempotency_key,
    unique=True,
    postgresql_where=Task.idempotency_key.isnot(None),
)


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(f"status IN {APPROVAL_STATUSES}", name="status_valid"),
        Index("ix_approvals_task_id", "task_id"),
        Index("ix_approvals_status", "status", postgresql_where="status = 'pending'"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    requested_at: Mapped[datetime] = created_at_column()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    step_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("task_steps.id", ondelete="CASCADE")
    )
    # Exactly what will run if approved (tool + arguments), shown to the user verbatim.
    details: Mapped[dict | None] = mapped_column(JSONB)


class TaskStep(Base):
    """One tool call in a task: the execution log."""

    __tablename__ = "task_steps"
    __table_args__ = (
        CheckConstraint(f"status IN {STEP_STATUSES}", name="status_valid"),
        CheckConstraint(f"risk IN {RISK_LEVELS}", name="risk_valid"),
        Index("ix_task_steps_task_id_seq", "task_id", "seq", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    tool: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_use_id: Mapped[str] = mapped_column(String(100), nullable=False)
    args: Mapped[dict] = mapped_column(JSONB, nullable=False)
    risk: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    result: Mapped[dict | None] = mapped_column(JSONB)
    started_at: Mapped[datetime] = created_at_column()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
