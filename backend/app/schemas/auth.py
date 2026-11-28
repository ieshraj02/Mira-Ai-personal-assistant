import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.user import PLATFORMS

Platform = Literal[PLATFORMS]  # type: ignore[valid-type]

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


class DeviceIn(BaseModel):
    device_name: str = Field(min_length=1, max_length=100)
    platform: Platform


class RegisterIn(BaseModel):
    username: str
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    device: DeviceIn | None = None

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        if not _USERNAME_RE.fullmatch(v):
            raise ValueError("3-32 characters: letters, digits, underscore, dot or hyphen")
        return v


class LoginIn(BaseModel):
    # Username or email.
    identifier: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=128)
    device: DeviceIn | None = None


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=200)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - not a secret
    expires_in: int
    device_id: uuid.UUID | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    created_at: datetime


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    device_name: str
    platform: str
    last_active: datetime
    revoked_at: datetime | None
    current: bool = False


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    device_id: uuid.UUID | None
    event_type: str
    description: str
    timestamp: datetime
