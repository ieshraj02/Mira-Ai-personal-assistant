"""Authentication service: registration, login, refresh-token rotation, logout, devices."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    password_needs_rehash,
    verify_password,
)
from app.models import Device, RefreshToken, User
from app.schemas.auth import DeviceIn, TokenPair
from app.services import audit


class AuthError(Exception):
    """Raised for any authentication failure. Message is safe to show to the client."""


class ConflictError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


async def register(
    session: AsyncSession,
    settings: Settings,
    username: str,
    email: str,
    password: str,
    device: DeviceIn | None,
) -> tuple[User, TokenPair]:
    existing = await session.scalar(
        select(User.id).where(
            or_(
                func.lower(User.username) == username.lower(),
                func.lower(User.email) == email.lower(),
            )
        )
    )
    if existing:
        raise ConflictError("That username or email is already registered.")
    user = User(username=username, email=email.lower(), password_hash=hash_password(password))
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:  # concurrent registration race
        await session.rollback()
        raise ConflictError("That username or email is already registered.") from exc
    dev = await _attach_device(session, user.id, device)
    audit.record(session, "auth.register", "Account created", user.id, dev.id if dev else None)
    tokens = await _issue_tokens(session, settings, user.id, dev.id if dev else None, uuid.uuid4())
    await session.commit()
    return user, tokens


async def login(
    session: AsyncSession,
    settings: Settings,
    identifier: str,
    password: str,
    device: DeviceIn | None,
) -> TokenPair:
    ident = identifier.strip().lower()
    user = await session.scalar(
        select(User).where(or_(func.lower(User.username) == ident, User.email == ident))
    )
    if user is None or not verify_password(password, user.password_hash):
        audit.record(
            session,
            "auth.login_failed",
            "Failed login attempt",
            user.id if user else None,
        )
        await session.commit()
        raise AuthError("Invalid credentials.")
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    dev = await _attach_device(session, user.id, device)
    audit.record(session, "auth.login", "Signed in", user.id, dev.id if dev else None)
    tokens = await _issue_tokens(session, settings, user.id, dev.id if dev else None, uuid.uuid4())
    await session.commit()
    return tokens


async def refresh(session: AsyncSession, settings: Settings, raw_token: str) -> TokenPair:
    token = await session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(raw_token))
        .with_for_update()
    )
    if token is None:
        raise AuthError("Invalid refresh token.")
    if token.revoked_at is not None:
        if await _is_concurrent_refresh(session, token):
            # Two clients of the same session (e.g. browser tabs) refreshed at the same moment.
            # Issue another pair in the same family instead of treating it as theft.
            tokens = await _issue_tokens(
                session, settings, token.user_id, token.device_id, token.family_id
            )
            await session.commit()
            return tokens
        # A rotated token was presented again: assume theft and kill the whole family.
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=_now())
        )
        audit.record(
            session,
            "auth.refresh_reuse",
            "Reused refresh token detected; session revoked",
            token.user_id,
            token.device_id,
        )
        await session.commit()
        raise AuthError("Invalid refresh token.")
    if token.expires_at <= _now():
        raise AuthError("Refresh token expired.")
    if token.device_id is not None:
        dev = await session.get(Device, token.device_id)
        if dev is None or dev.revoked_at is not None:
            raise AuthError("Device has been revoked.")
        dev.last_active = _now()
    token.revoked_at = _now()
    tokens = await _issue_tokens(session, settings, token.user_id, token.device_id, token.family_id)
    await session.commit()
    return tokens


# Window in which re-presenting a just-rotated refresh token is treated as a benign race.
REUSE_GRACE = timedelta(seconds=10)


async def _is_concurrent_refresh(session: AsyncSession, token: RefreshToken) -> bool:
    assert token.revoked_at is not None
    if _now() - token.revoked_at > REUSE_GRACE:
        return False
    # Only rotation leaves live tokens in the family; logout and device revocation don't.
    live = await session.scalar(
        select(func.count())
        .select_from(RefreshToken)
        .where(
            RefreshToken.family_id == token.family_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > _now(),
        )
    )
    return bool(live)


async def logout(session: AsyncSession, raw_token: str) -> None:
    token = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_token))
    )
    if token is None:
        return
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    audit.record(session, "auth.logout", "Signed out", token.user_id, token.device_id)
    await session.commit()


async def revoke_device(session: AsyncSession, user_id: uuid.UUID, device_id: uuid.UUID) -> bool:
    dev = await session.scalar(
        select(Device).where(Device.id == device_id, Device.user_id == user_id)
    )
    if dev is None:
        return False
    dev.revoked_at = dev.revoked_at or _now()
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.device_id == device_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    audit.record(session, "device.revoked", f"Device '{dev.device_name}' revoked", user_id, dev.id)
    await session.commit()
    return True


async def _attach_device(
    session: AsyncSession, user_id: uuid.UUID, device: DeviceIn | None
) -> Device | None:
    if device is None:
        return None
    dev = Device(user_id=user_id, device_name=device.device_name, platform=device.platform)
    session.add(dev)
    await session.flush()
    audit.record(
        session,
        "device.registered",
        f"Device '{device.device_name}' ({device.platform}) registered",
        user_id,
        dev.id,
    )
    return dev


async def _issue_tokens(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    device_id: uuid.UUID | None,
    family_id: uuid.UUID,
) -> TokenPair:
    access, ttl = create_access_token(settings, user_id, device_id)
    raw, digest = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user_id,
            device_id=device_id,
            family_id=family_id,
            token_hash=digest,
            expires_at=_now() + timedelta(days=settings.refresh_token_days),
        )
    )
    await session.flush()
    return TokenPair(access_token=access, refresh_token=raw, expires_in=ttl, device_id=device_id)
