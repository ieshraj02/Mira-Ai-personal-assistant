import uuid
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select, update

from app.core.ratelimit import SlidingWindowLimiter
from app.models import AuditEvent, RefreshToken, User
from tests.conftest import REGISTER, bearer

API = "/api/v1"


async def test_register_returns_tokens_and_hashes_password(client, registered, db):
    assert registered["token_type"] == "bearer"
    assert registered["device_id"]
    user = await db.scalar(select(User))
    assert user.password_hash.startswith("$argon2")
    assert REGISTER["password"] not in user.password_hash
    # Refresh token is stored only as a hash.
    tok = await db.scalar(select(RefreshToken))
    assert tok.token_hash != registered["refresh_token"]
    assert len(tok.token_hash) == 64


async def test_register_duplicate_is_case_insensitive(client, registered):
    r = await client.post(
        f"{API}/auth/register",
        json={**REGISTER, "username": "ESH", "email": "other@example.com"},
    )
    assert r.status_code == 409
    r = await client.post(
        f"{API}/auth/register",
        json={**REGISTER, "username": "other", "email": "ESH@Example.com"},
    )
    assert r.status_code == 409


async def test_register_validation(client):
    r = await client.post(f"{API}/auth/register", json={**REGISTER, "password": "short"})
    assert r.status_code == 422
    assert r.json()["errors"][0]["field"] == "password"
    r = await client.post(f"{API}/auth/register", json={**REGISTER, "username": "bad name!"})
    assert r.status_code == 422
    bad_device = {**REGISTER, "device": {"device_name": "x", "platform": "toaster"}}
    r = await client.post(f"{API}/auth/register", json=bad_device)
    assert r.status_code == 422


async def test_login_with_username_or_email(client, registered):
    for ident in ("esh", "ESH@example.com"):
        r = await client.post(
            f"{API}/auth/login", json={"identifier": ident, "password": REGISTER["password"]}
        )
        assert r.status_code == 200, r.text
        assert r.json()["device_id"] is None


async def test_login_failure_is_generic_and_audited(client, registered, db):
    wrong = await client.post(f"{API}/auth/login", json={"identifier": "esh", "password": "nope"})
    unknown = await client.post(
        f"{API}/auth/login", json={"identifier": "ghost", "password": "nope"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    events = (
        await db.scalars(select(AuditEvent).where(AuditEvent.event_type == "auth.login_failed"))
    ).all()
    assert len(events) == 2


async def test_me_requires_valid_token(client, registered, settings):
    assert (await client.get(f"{API}/me")).status_code == 401
    bad = {"Authorization": "Bearer not-a-jwt"}
    assert (await client.get(f"{API}/me", headers=bad)).status_code == 401
    r = await client.get(f"{API}/me", headers=bearer(registered))
    assert r.status_code == 200
    assert r.json()["username"] == "esh"
    assert "password_hash" not in r.json()


async def test_expired_and_forged_tokens_rejected(client, registered, settings):
    claims = jwt.decode(registered["access_token"], options={"verify_signature": False})
    expired = {**claims, "exp": datetime.now(UTC) - timedelta(seconds=1)}
    secret = settings.jwt_secret.get_secret_value()
    tok = jwt.encode(expired, secret, algorithm="HS256")
    r = await client.get(f"{API}/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401
    forged = jwt.encode(claims, "wrong-secret-" + "y" * 40, algorithm="HS256")
    r = await client.get(f"{API}/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401
    # alg=none must never be accepted.
    none_tok = jwt.encode(claims, None, algorithm="none")
    r = await client.get(f"{API}/me", headers={"Authorization": f"Bearer {none_tok}"})
    assert r.status_code == 401


async def test_refresh_rotates_and_detects_reuse(client, registered, db):
    old = registered["refresh_token"]
    r = await client.post(f"{API}/auth/refresh", json={"refresh_token": old})
    assert r.status_code == 200
    new = r.json()["refresh_token"]
    assert new != old
    # Simulate the reuse happening after the concurrent-refresh grace window.
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.revoked_at.isnot(None))
        .values(revoked_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db.commit()
    # Reusing the rotated token fails and revokes the whole family, including the new one.
    assert (
        await client.post(f"{API}/auth/refresh", json={"refresh_token": old})
    ).status_code == 401
    assert (
        await client.post(f"{API}/auth/refresh", json={"refresh_token": new})
    ).status_code == 401


async def test_logout_revokes_refresh(client, registered):
    rt = registered["refresh_token"]
    assert (await client.post(f"{API}/auth/logout", json={"refresh_token": rt})).status_code == 204
    assert (await client.post(f"{API}/auth/refresh", json={"refresh_token": rt})).status_code == 401


async def test_device_list_and_revocation(client, registered):
    other = await client.post(
        f"{API}/auth/login",
        json={
            "identifier": "esh",
            "password": REGISTER["password"],
            "device": {"device_name": "Pixel", "platform": "android"},
        },
    )
    phone = other.json()
    r = await client.get(f"{API}/me/devices", headers=bearer(registered))
    devices = r.json()
    assert {d["platform"] for d in devices} == {"windows", "android"}
    assert [d["current"] for d in devices if d["platform"] == "windows"] == [True]

    r = await client.delete(f"{API}/me/devices/{phone['device_id']}", headers=bearer(registered))
    assert r.status_code == 204
    # Revoked device loses both its access token and its refresh token immediately.
    assert (await client.get(f"{API}/me", headers=bearer(phone))).status_code == 401
    r = await client.post(f"{API}/auth/refresh", json={"refresh_token": phone["refresh_token"]})
    assert r.status_code == 401
    # Can't revoke someone else's / unknown device.
    r = await client.delete(f"{API}/me/devices/{uuid.uuid4()}", headers=bearer(registered))
    assert r.status_code == 404


async def test_audit_log_lists_own_events(client, registered):
    r = await client.get(f"{API}/me/audit", headers=bearer(registered))
    types = {e["event_type"] for e in r.json()}
    assert {"auth.register", "device.registered"} <= types


async def test_rate_limit(app, client):
    app.state.auth_limiter = SlidingWindowLimiter(limit=3)
    body = {"identifier": "x", "password": "y"}
    codes = [(await client.post(f"{API}/auth/login", json=body)).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]


async def test_concurrent_refresh_within_grace_is_allowed(client, registered):
    old = registered["refresh_token"]
    first = await client.post(f"{API}/auth/refresh", json={"refresh_token": old})
    second = await client.post(f"{API}/auth/refresh", json={"refresh_token": old})
    assert first.status_code == second.status_code == 200
    # Both new tokens remain usable.
    for r in (first, second):
        rt = r.json()["refresh_token"]
        assert (
            await client.post(f"{API}/auth/refresh", json={"refresh_token": rt})
        ).status_code == 200


async def test_no_grace_after_logout(client, registered):
    rt = registered["refresh_token"]
    await client.post(f"{API}/auth/logout", json={"refresh_token": rt})
    assert (await client.post(f"{API}/auth/refresh", json={"refresh_token": rt})).status_code == 401
