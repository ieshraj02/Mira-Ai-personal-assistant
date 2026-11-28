import uuid

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.deps import PrincipalDep, SessionDep
from app.models import AuditEvent, Device
from app.schemas.auth import AuditEventOut, DeviceOut, UserOut
from app.services import auth as auth_service

router = APIRouter(prefix="/me", tags=["account"])


@router.get("", response_model=UserOut)
async def me(principal: PrincipalDep):
    return principal.user


@router.get("/devices", response_model=list[DeviceOut])
async def devices(principal: PrincipalDep, session: SessionDep):
    rows = await session.scalars(
        select(Device)
        .where(Device.user_id == principal.user.id)
        .order_by(Device.last_active.desc())
    )
    out = []
    for d in rows:
        item = DeviceOut.model_validate(d)
        item.current = d.id == principal.device_id
        out.append(item)
    return out


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_device(device_id: uuid.UUID, principal: PrincipalDep, session: SessionDep):
    if not await auth_service.revoke_device(session, principal.user.id, device_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/audit", response_model=list[AuditEventOut])
async def audit_log(
    principal: PrincipalDep, session: SessionDep, limit: int = Query(50, ge=1, le=200)
):
    rows = await session.scalars(
        select(AuditEvent)
        .where(AuditEvent.user_id == principal.user.id)
        .order_by(AuditEvent.timestamp.desc())
        .limit(limit)
    )
    return list(rows)
