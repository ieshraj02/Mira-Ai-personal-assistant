import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent


def record(
    session: AsyncSession,
    event_type: str,
    description: str,
    user_id: uuid.UUID | None = None,
    device_id: uuid.UUID | None = None,
) -> None:
    """Add an audit event to the current unit of work (committed with the caller's transaction)."""
    session.add(
        AuditEvent(
            user_id=user_id, device_id=device_id, event_type=event_type, description=description
        )
    )
