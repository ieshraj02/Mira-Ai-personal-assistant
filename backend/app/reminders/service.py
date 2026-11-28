"""Create, change and deliver reminders.

Times are stored in UTC with the user's IANA time zone beside them, so a reminder repeating
"daily at 09:00" stays at 09:00 local time across daylight-saving changes.

Delivery: a background loop finds due reminders, marks them fired, and pushes a `reminder`
event to every signed-in device. A device that was offline picks up unacknowledged reminders
from GET /reminders/alerts when it reconnects, so nothing is lost while the app is closed.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Reminder
from app.services import audit

log = logging.getLogger(__name__)

MAX_SCHEDULED = 500
# A one-off reminder delivered later than this (server was off) is marked "missed".
LATE_AFTER = timedelta(hours=6)


class ReminderError(Exception):
    """A problem explained in plain words."""


def _now() -> datetime:
    return datetime.now(UTC)


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ReminderError(f"Unknown time zone: {name}") from exc


def next_occurrence(due: datetime, repeat: str, tz: str, after: datetime) -> datetime:
    """The first repeat of `due` (same local time of day) that falls after `after`."""
    z = zone(tz)
    local = due.astimezone(z)
    wall = local.replace(tzinfo=None)
    step = timedelta(days=7 if repeat == "weekly" else 1)
    while True:
        wall += step
        if repeat == "weekdays" and wall.weekday() >= 5:
            continue
        # Attach the zone to the wall-clock time so DST shifts keep the local hour.
        candidate = wall.replace(tzinfo=z).astimezone(UTC)
        if candidate > after:
            return candidate


def to_dict(r: Reminder) -> dict:
    return {
        "id": str(r.id),
        "text": r.text,
        "due_at": r.due_at.isoformat(),
        "timezone": r.timezone,
        "repeat": r.repeat,
        "status": r.status,
        "source": r.source,
        "fired_at": r.fired_at.isoformat() if r.fired_at else None,
        "acknowledged_at": r.acknowledged_at.isoformat() if r.acknowledged_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def _check_due(due_at: datetime) -> datetime:
    if due_at.tzinfo is None:
        raise ReminderError(
            "The time needs a time zone offset, for example 2026-12-01T09:00+01:00."
        )
    due = due_at.astimezone(UTC)
    if due < _now() - timedelta(minutes=1):
        raise ReminderError("That time has already passed.")
    if due > _now() + timedelta(days=366 * 5):
        raise ReminderError("Reminders can be set up to five years ahead.")
    return due


async def create(
    session: AsyncSession,
    user_id: uuid.UUID,
    text: str,
    due_at: datetime,
    timezone: str | None,
    repeat: str | None = None,
    source: str = "manual",
) -> Reminder:
    text = " ".join(text.split())
    if not 1 <= len(text) <= 500:
        raise ReminderError("A reminder needs 1 to 500 characters of text.")
    zone(timezone)
    due = _check_due(due_at)
    count = len(
        (
            await session.scalars(
                select(Reminder.id).where(
                    Reminder.user_id == user_id, Reminder.status == "scheduled"
                )
            )
        ).all()
    )
    if count >= MAX_SCHEDULED:
        raise ReminderError(f"You already have {MAX_SCHEDULED} reminders scheduled.")
    r = Reminder(
        user_id=user_id,
        text=text,
        due_at=due,
        timezone=timezone or "UTC",
        repeat=repeat,
        source=source,
        status="scheduled",
    )
    session.add(r)
    audit.record(session, "reminder.created", f"Reminder set: {text}"[:500], user_id)
    await session.flush()
    return r


async def get(session: AsyncSession, user_id: uuid.UUID, reminder_id: uuid.UUID) -> Reminder:
    r = await session.scalar(
        select(Reminder).where(Reminder.id == reminder_id, Reminder.user_id == user_id)
    )
    if r is None:
        raise ReminderError("Reminder not found.")
    return r


async def update(
    session: AsyncSession,
    user_id: uuid.UUID,
    reminder_id: uuid.UUID,
    *,
    text: str | None = None,
    due_at: datetime | None = None,
    timezone: str | None = None,
    repeat: str | None = None,
    clear_repeat: bool = False,
) -> Reminder:
    r = await get(session, user_id, reminder_id)
    if text is not None:
        text = " ".join(text.split())
        if not 1 <= len(text) <= 500:
            raise ReminderError("A reminder needs 1 to 500 characters of text.")
        r.text = text
    if timezone is not None:
        zone(timezone)
        r.timezone = timezone
    if due_at is not None:
        r.due_at = _check_due(due_at)
        r.status = "scheduled"
        r.fired_at = None
        r.acknowledged_at = None
    if clear_repeat:
        r.repeat = None
    elif repeat is not None:
        r.repeat = repeat
    r.updated_at = _now()
    await session.flush()
    return r


async def cancel(session: AsyncSession, user_id: uuid.UUID, reminder_id: uuid.UUID) -> Reminder:
    r = await get(session, user_id, reminder_id)
    r.status = "cancelled"
    r.updated_at = _now()
    audit.record(session, "reminder.cancelled", f"Reminder cancelled: {r.text}"[:500], user_id)
    await session.flush()
    return r


async def acknowledge(
    session: AsyncSession, user_id: uuid.UUID, reminder_id: uuid.UUID
) -> Reminder:
    r = await get(session, user_id, reminder_id)
    r.acknowledged_at = _now()
    await session.flush()
    return r


async def alerts(session: AsyncSession, user_id: uuid.UUID) -> list[Reminder]:
    """Fired reminders nobody has dismissed yet (newest first)."""
    rows = await session.scalars(
        select(Reminder)
        .where(
            Reminder.user_id == user_id,
            Reminder.fired_at.is_not(None),
            Reminder.status != "cancelled",
            or_(
                Reminder.acknowledged_at.is_(None),
                Reminder.acknowledged_at < Reminder.fired_at,
            ),
        )
        .order_by(Reminder.fired_at.desc())
        .limit(50)
    )
    return list(rows)


async def list_for(
    session: AsyncSession, user_id: uuid.UUID, include_past: bool = False, limit: int = 200
) -> list[Reminder]:
    stmt = select(Reminder).where(Reminder.user_id == user_id)
    if not include_past:
        stmt = stmt.where(Reminder.status == "scheduled")
    else:
        stmt = stmt.where(Reminder.status != "cancelled")
    return list(await session.scalars(stmt.order_by(Reminder.due_at).limit(limit)))


async def fire_due(
    session: AsyncSession, now: datetime | None = None
) -> list[tuple[Reminder, bool]]:
    """Mark due reminders fired; returns (reminder, late) pairs to announce.

    Uses SKIP LOCKED so two server processes never deliver the same reminder twice.
    """
    now = now or _now()
    rows = (
        await session.scalars(
            select(Reminder)
            .where(and_(Reminder.status == "scheduled", Reminder.due_at <= now))
            .order_by(Reminder.due_at)
            .limit(200)
            .with_for_update(skip_locked=True)
        )
    ).all()
    fired: list[tuple[Reminder, bool]] = []
    for r in rows:
        late = now - r.due_at > LATE_AFTER
        r.fired_at = now
        r.updated_at = now
        if r.repeat:
            r.due_at = next_occurrence(r.due_at, r.repeat, r.timezone, now)
        else:
            r.status = "missed" if late else "done"
        fired.append((r, late))
    return fired


class ReminderRuntime:
    """Background delivery loop, started with the app."""

    def __init__(self, hub, interval: float) -> None:
        self.hub = hub
        self.interval = interval
        self.sessionmaker = None

    async def tick(self) -> int:
        if self.sessionmaker is None:
            return 0
        async with self.sessionmaker() as session:
            fired = await fire_due(session)
            events = [
                (
                    r.user_id,
                    {
                        "type": "reminder",
                        "id": str(r.id),
                        "text": r.text,
                        "due_at": (r.fired_at or _now()).isoformat(),
                        "late": late,
                    },
                )
                for r, late in fired
            ]
            await session.commit()
        users = set()
        for user_id, event in events:
            users.add(user_id)
            await self.hub.publish(user_id, event)
        for user_id in users:
            await self.hub.publish(user_id, {"type": "sync", "entity": "reminders"})
        return len(events)

    async def run_forever(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # keep delivering even if one pass fails (e.g. DB restart)
                log.exception("reminder check failed")
            await asyncio.sleep(self.interval)
