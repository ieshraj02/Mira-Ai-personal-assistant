"""Tasks (computer and productivity actions), approvals and connected desktop agents."""

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import PrincipalDep, SessionDep
from app.models import Approval, Task, TaskStep
from app.tasks.engine import TaskError

router = APIRouter(tags=["tasks"])


class TaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: str = Field(min_length=3, max_length=4000)
    idempotency_key: str | None = Field(None, min_length=8, max_length=100)
    # The browser's IANA time zone, so "tomorrow at 9" means the user's 9 o'clock.
    timezone: str | None = Field(None, max_length=64)


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    seq: int
    tool: str
    args: dict
    risk: str
    status: str
    result: dict | None
    started_at: datetime
    finished_at: datetime | None


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID
    step_id: uuid.UUID | None
    action: str
    details: dict | None
    status: str
    requested_at: datetime
    resolved_at: datetime | None


class TaskOut(BaseModel):
    id: uuid.UUID
    task_name: str
    description: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    final: str | None = None
    error: str | None = None
    steps: list[StepOut] = []
    approvals: list[ApprovalOut] = []


def _out(t: Task, steps=(), approvals=()) -> TaskOut:
    r = t.execution_result or {}
    return TaskOut(
        id=t.id,
        task_name=t.task_name,
        description=t.description,
        status=t.status,
        created_at=t.created_at,
        updated_at=t.updated_at,
        completed_at=t.completed_at,
        final=r.get("final"),
        error=r.get("error"),
        steps=[StepOut.model_validate(s) for s in steps],
        approvals=[ApprovalOut.model_validate(a) for a in approvals],
    )


async def _detail(session, task: Task) -> TaskOut:
    steps = await session.scalars(
        select(TaskStep).where(TaskStep.task_id == task.id).order_by(TaskStep.seq)
    )
    approvals = await session.scalars(
        select(Approval).where(Approval.task_id == task.id).order_by(Approval.requested_at)
    )
    return _out(task, steps.all(), approvals.all())


@router.post("/tasks", response_model=TaskOut)
async def create_task(
    body: TaskIn, request: Request, response: Response, principal: PrincipalDep, session: SessionDep
):
    try:
        task, created = await request.app.state.tasks.create(
            session, principal.user.id, body.request, body.idempotency_key, body.timezone
        )
    except TaskError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    await session.refresh(task)
    return await _detail(session, task)


@router.get("/tasks", response_model=list[TaskOut])
async def list_tasks(
    principal: PrincipalDep, session: SessionDep, limit: int = Query(50, ge=1, le=200)
):
    rows = await session.scalars(
        select(Task)
        .where(Task.user_id == principal.user.id)
        .order_by(Task.created_at.desc())
        .limit(limit)
    )
    return [_out(t) for t in rows]


@router.get("/tasks/{task_id}", response_model=TaskOut)
async def get_task(task_id: uuid.UUID, principal: PrincipalDep, session: SessionDep):
    task = await session.scalar(
        select(Task).where(Task.id == task_id, Task.user_id == principal.user.id)
    )
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found.")
    return await _detail(session, task)


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
async def cancel_task(
    task_id: uuid.UUID, request: Request, principal: PrincipalDep, session: SessionDep
):
    try:
        task = await request.app.state.tasks.cancel(session, principal.user.id, task_id)
    except TaskError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return await _detail(session, task)


@router.get("/approvals", response_model=list[ApprovalOut])
async def list_approvals(principal: PrincipalDep, session: SessionDep, pending_only: bool = True):
    stmt = (
        select(Approval)
        .join(Task, Task.id == Approval.task_id)
        .where(Task.user_id == principal.user.id)
        .order_by(Approval.requested_at.desc())
        .limit(100)
    )
    if pending_only:
        stmt = stmt.where(Approval.status == "pending")
    return [ApprovalOut.model_validate(a) for a in await session.scalars(stmt)]


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool


@router.post("/approvals/{approval_id}", response_model=TaskOut)
async def decide(
    approval_id: uuid.UUID,
    body: DecisionIn,
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
):
    try:
        task = await request.app.state.tasks.decide(
            session, principal.user.id, approval_id, body.approve
        )
    except TaskError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await session.refresh(task)
    return await _detail(session, task)


@router.get("/agents")
async def list_agents(request: Request, principal: PrincipalDep):
    return [
        {
            "name": a.name,
            "device_id": str(a.device_id) if a.device_id else None,
            "tools": a.tools,
            "info": a.info,
        }
        for a in request.app.state.agents.list(principal.user.id)
    ]
