"""Health checks, WebSocket auth, encryption at rest, schema constraints and retention."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.core.crypto import SecretBox
from app.main import create_app
from app.models import AuditEvent, Integration, Memory, Task, User
from app.services.retention import purge_expired
from tests.conftest import REGISTER

API = "/api/v1"


async def test_health(client):
    assert (await client.get(f"{API}/health/live")).json() == {"status": "ok"}
    r = await client.get(f"{API}/health/ready")
    assert r.status_code == 200
    assert r.json()["checks"]["pgvector"]["status"] == "ok"


def test_ready_reports_degraded_when_db_down():
    s = Settings(database_url="postgresql+asyncpg://postgres@localhost:1/nope")
    with TestClient(create_app(s)) as c:
        r = c.get(f"{API}/health/ready")
    assert r.status_code == 503
    assert r.json()["checks"]["database"]["status"] == "error"


def test_startup_refuses_weak_secrets():
    with pytest.raises(RuntimeError, match="MIRA_JWT_SECRET"):
        create_app(Settings(jwt_secret="short"))


def test_websocket_auth_flow():
    with TestClient(create_app()) as c:
        tokens = c.post(f"{API}/auth/register", json=REGISTER).json()
        with c.websocket_connect(f"{API}/ws") as ws:
            ws.send_json({"type": "auth", "token": tokens["access_token"]})
            ready = ws.receive_json()
            assert ready["type"] == "ready"
            assert ready["device_id"] == tokens["device_id"]
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}
            ws.send_json({"type": "nonsense"})
            assert ws.receive_json()["code"] == "unknown_type"


def test_websocket_rejects_bad_token():
    with TestClient(create_app()) as c:
        with c.websocket_connect(f"{API}/ws") as ws:
            ws.send_json({"type": "auth", "token": "garbage"})
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()
            assert exc.value.code == 4401
        with c.websocket_connect(f"{API}/ws") as ws:
            ws.send_json({"type": "ping"})
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()
            assert exc.value.code == 4400


async def _user(db) -> User:
    u = User(username="user1", email="u1@example.com", password_hash="x")
    db.add(u)
    await db.commit()
    return u


async def test_integration_credentials_encrypted_at_rest(db, settings):
    u = await _user(db)
    box = SecretBox(settings)
    db.add(
        Integration(
            user_id=u.id,
            provider="google",
            connection_status="connected",
            encrypted_credentials=box.encrypt({"refresh_token": "super-secret-value"}),
        )
    )
    await db.commit()
    raw = await db.scalar(text("SELECT encrypted_credentials FROM integrations"))
    assert b"super-secret-value" not in raw
    assert box.decrypt(raw) == {"refresh_token": "super-secret-value"}
    other = SecretBox(Settings(secret_encryption_key="A" * 43 + "="))
    with pytest.raises(ValueError):
        other.decrypt(raw)


async def test_memory_vector_search(db):
    u = await _user(db)
    a = [1.0] + [0.0] * 1535
    b = [0.0, 1.0] + [0.0] * 1534
    db.add_all(
        [
            Memory(user_id=u.id, category="preference", content="likes tea", embedding=a),
            Memory(user_id=u.id, category="project", content="building MIRA", embedding=b),
        ]
    )
    await db.commit()
    nearest = await db.scalar(
        select(Memory.content).order_by(Memory.embedding.cosine_distance(a)).limit(1)
    )
    assert nearest == "likes tea"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"status": "completed"},  # completed without completed_at
        {"status": "requested", "completed_at": datetime.now(UTC)},
        {"status": "done"},  # not a valid status
    ],
)
async def test_task_status_constraints(db, kwargs):
    u = await _user(db)
    db.add(Task(user_id=u.id, task_name="t", **kwargs))
    with pytest.raises(IntegrityError):
        await db.commit()


async def test_task_idempotency_key_unique_per_user(db):
    u = await _user(db)
    db.add(Task(user_id=u.id, task_name="t", idempotency_key="k1"))
    await db.commit()
    db.add(Task(user_id=u.id, task_name="t", idempotency_key="k1"))
    with pytest.raises(IntegrityError):
        await db.commit()


async def test_memory_importance_range(db):
    u = await _user(db)
    db.add(Memory(user_id=u.id, category="fact", content="x", importance=1.5))
    with pytest.raises(IntegrityError):
        await db.commit()


async def test_retention_purge(db, settings):
    u = await _user(db)
    past = datetime.now(UTC) - timedelta(days=1)
    db.add_all(
        [
            Memory(user_id=u.id, category="session", content="old", expires_at=past),
            Memory(user_id=u.id, category="fact", content="keep"),
            AuditEvent(
                id=uuid.uuid4(),
                user_id=u.id,
                event_type="x",
                description="ancient",
                timestamp=datetime.now(UTC) - timedelta(days=400),
            ),
            AuditEvent(user_id=u.id, event_type="x", description="recent"),
        ]
    )
    await db.commit()
    result = await purge_expired(db, settings)
    assert result.memories == 1 and result.audit_events == 1
    assert (await db.scalars(select(Memory.content))).all() == ["keep"]
    assert (await db.scalars(select(AuditEvent.description))).all() == ["recent"]


async def test_deleting_user_cascades(db):
    u = await _user(db)
    db.add(Memory(user_id=u.id, category="fact", content="x"))
    await db.commit()
    await db.delete(u)
    await db.commit()
    assert await db.scalar(select(Memory)) is None


def test_websocket_chat_streams_and_syncs_other_devices():
    from tests.conftest import bearer
    from tests.fakes import FakeFactory, Script

    app = create_app()
    fake = FakeFactory()
    fake.scripts["gemini"] = Script("Hello from Gemini")
    with TestClient(app) as c:
        app.state.providers = fake
        app.state.orchestrator.factory = fake
        tokens = c.post(f"{API}/auth/register", json=REGISTER).json()
        c.put(f"{API}/keys/gemini", json={"api_key": "k-12345678"}, headers=bearer(tokens))
        with c.websocket_connect(f"{API}/ws") as phone, c.websocket_connect(f"{API}/ws") as ws:
            for s in (phone, ws):
                s.send_json({"type": "auth", "token": tokens["access_token"]})
                assert s.receive_json()["type"] == "ready"
            ws.send_json({"type": "chat", "request_id": "r1", "text": "hello"})
            events = []
            while True:
                ev = ws.receive_json()
                events.append(ev)
                if ev["type"] in ("done", "error"):
                    break
            types_ = [e["type"] for e in events]
            assert types_[0] == "conversation" and "route" in types_ and types_[-1] == "done"
            deltas = "".join(e["text"] for e in events if e["type"] == "delta")
            assert deltas == "Hello from Gemini"
            assert all(e["request_id"] == "r1" for e in events)
            sync = phone.receive_json()
            assert sync["type"] == "sync" and sync["entity"] == "conversation"
