import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import TokenError, decode_access_token
from app.models import Device, User

_bearer = HTTPBearer(auto_error=False)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@dataclass
class Principal:
    user: User
    device_id: uuid.UUID | None


_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated.",
    headers={"WWW-Authenticate": "Bearer"},
)


async def authenticate_token(session: AsyncSession, settings: Settings, token: str) -> Principal:
    """Validate an access token and return the principal. Raises the 401 HTTPException."""
    try:
        payload = decode_access_token(settings, token)
        user_id = uuid.UUID(payload["sub"])
        device_id = uuid.UUID(payload["did"]) if payload.get("did") else None
    except (TokenError, ValueError) as exc:
        raise _UNAUTHORIZED from exc
    user = await session.get(User, user_id)
    if user is None:
        raise _UNAUTHORIZED
    if device_id is not None:
        device = await session.get(Device, device_id)
        if device is None or device.revoked_at is not None or device.user_id != user.id:
            raise _UNAUTHORIZED
    return Principal(user=user, device_id=device_id)


async def get_principal(
    session: SessionDep,
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    if creds is None or creds.scheme.lower() != "bearer":
        raise _UNAUTHORIZED
    return await authenticate_token(session, settings, creds.credentials)


PrincipalDep = Annotated[Principal, Depends(get_principal)]
