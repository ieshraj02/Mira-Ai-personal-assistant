"""Reminders: create, list, change, cancel, and dismiss delivered ones."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.api.deps import PrincipalDep, SessionDep
from app.reminders import service
from app.reminders.service import ReminderError

router = APIRouter(prefix="/reminders", tags=["reminders"])

Repeat = Literal["daily", "weekdays", "weekly"]


class ReminderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=500)
    due_at: AwareDatetime
    timezone: str = Field("UTC", max_length=64)
    repeat: Repeat | None = None


class ReminderPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(None, min_length=1, max_length=500)
    due_at: AwareDatetime | None = None
    timezone: str | None = Field(None, max_length=64)
    repeat: Repeat | None = None
    clear_repeat: bool = False


async def _changed(request: Request, user_id) -> None:
    await request.app.state.hub.publish(user_id, {"type": "sync", "entity": "reminders"})


def _bad(exc: ReminderError) -> HTTPException:
    code = status.HTTP_404_NOT_FOUND if "not found" in str(exc) else status.HTTP_400_BAD_REQUEST
    return HTTPException(code, str(exc))


@router.get("")
async def list_reminders(principal: PrincipalDep, session: SessionDep, include_past: bool = False):
    rows = await service.list_for(session, principal.user.id, include_past)
    return [service.to_dict(r) for r in rows]


@router.get("/alerts")
async def alerts(principal: PrincipalDep, session: SessionDep):
    return [service.to_dict(r) for r in await service.alerts(session, principal.user.id)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(body: ReminderIn, request: Request, principal: PrincipalDep, session: SessionDep):
    try:
        r = await service.create(
            session, principal.user.id, body.text, body.due_at, body.timezone, body.repeat
        )
    except ReminderError as exc:
        raise _bad(exc) from exc
    await session.commit()
    await session.refresh(r)
    await _changed(request, principal.user.id)
    return service.to_dict(r)


@router.patch("/{reminder_id}")
async def update(
    reminder_id: uuid.UUID,
    body: ReminderPatch,
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
):
    try:
        r = await service.update(
            session,
            principal.user.id,
            reminder_id,
            text=body.text,
            due_at=body.due_at,
            timezone=body.timezone,
            repeat=body.repeat,
            clear_repeat=body.clear_repeat,
        )
    except ReminderError as exc:
        raise _bad(exc) from exc
    await session.commit()
    await session.refresh(r)
    await _changed(request, principal.user.id)
    return service.to_dict(r)


@router.delete("/{reminder_id}")
async def cancel(
    reminder_id: uuid.UUID, request: Request, principal: PrincipalDep, session: SessionDep
):
    try:
        r = await service.cancel(session, principal.user.id, reminder_id)
    except ReminderError as exc:
        raise _bad(exc) from exc
    await session.commit()
    await session.refresh(r)
    await _changed(request, principal.user.id)
    return service.to_dict(r)


@router.post("/{reminder_id}/ack")
async def acknowledge(
    reminder_id: uuid.UUID, request: Request, principal: PrincipalDep, session: SessionDep
):
    try:
        r = await service.acknowledge(session, principal.user.id, reminder_id)
    except ReminderError as exc:
        raise _bad(exc) from exc
    await session.commit()
    await session.refresh(r)
    # Other devices drop the notification too.
    await request.app.state.hub.publish(
        principal.user.id, {"type": "reminder.ack", "id": str(reminder_id)}
    )
    return service.to_dict(r)
