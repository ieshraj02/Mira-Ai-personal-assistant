"""Phase 3: long-term memory. Uses a deterministic bag-of-words embedder instead of a real
embedding API, so similarity behaviour is predictable; real Gemini/OpenAI embeddings are only
exercised by tests/live."""

import hashlib
import json
import math
import re

import pytest
from sqlalchemy import select

from app.ai.types import ProviderError
from app.memory import service
from app.models import AuditEvent, Memory
from app.models.memory import EMBEDDING_DIMENSIONS
from tests.conftest import add_key, bearer
from tests.fakes import Script

API = "/api/v1"


class FakeEmbedder:
    model = "fake-embed-1"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    async def embed(self, texts, query=False):
        self.calls += 1
        if self.fail:
            raise ProviderError("gemini", "unavailable", "embedding service down")
        out = []
        for t in texts:
            v = [0.0] * EMBEDDING_DIMENSIONS
            for w in re.findall(r"\w+", t.lower()):
                if len(w) > 2 and w not in {"the", "and", "user", "that"}:
                    v[int(hashlib.sha256(w.encode()).hexdigest(), 16) % EMBEDDING_DIMENSIONS] += 1
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v] if any(v) else [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1))
        return out


@pytest.fixture
def embedder(app):
    e = FakeEmbedder()

    class Factory:
        def make(self, provider, key, model):
            return e

    app.state.memory.embedders = Factory()
    return e


async def chat(client, tokens, text, conversation_id=None):
    body = {"text": text}
    if conversation_id:
        body["conversation_id"] = conversation_id
    r = await client.post(f"{API}/chat", json=body, headers=bearer(tokens))
    assert r.status_code == 200, r.text
    return r.json()


async def memories(client, tokens, **params):
    r = await client.get(f"{API}/memories", params=params, headers=bearer(tokens))
    assert r.status_code == 200, r.text
    return r.json()


# ---- pure helpers -----------------------------------------------------------------------------


def test_explicit_request_and_gate():
    assert service.explicit_request("Remember that my sister is called Ana.") == (
        "my sister is called Ana"
    )
    assert service.explicit_request("hey mira, please remember I take the 8:10 train")
    assert service.explicit_request("What do you remember about Rome?") is None
    assert service.worth_checking("I prefer short answers in the morning")
    assert not service.worth_checking("What's the capital of Peru?")


def test_parse_extraction_filters_bad_items():
    raw = (
        "```json\n"
        + json.dumps(
            {
                "memories": [
                    {
                        "content": "User prefers metric units",
                        "category": "preference",
                        "importance": 0.7,
                    },
                    {"content": "User's password: hunter2", "category": "fact"},
                    {"content": "Card 4111111111111111", "category": "fact"},
                    {"content": "Something", "category": "gossip"},
                    {
                        "content": "User is planning a trip to Lisbon",
                        "category": "plan",
                        "ttl_days": 30,
                    },
                    "nonsense",
                ]
            }
        )
        + "\n```"
    )
    items = service.parse_extraction(raw)
    assert [i["content"] for i in items] == [
        "User prefers metric units",
        "User is planning a trip to Lisbon",
    ]
    assert items[1]["ttl_days"] == 30
    assert service.parse_extraction("not json at all") == []
    assert service.parse_extraction('Sure! {"memories": []} hope that helps') == []


# ---- API --------------------------------------------------------------------------------------


async def test_crud_dedup_and_isolation(client, registered, fake, embedder, db):
    await add_key(client, registered, "gemini")
    h = bearer(registered)
    r = await client.post(
        f"{API}/memories",
        json={"content": "User prefers dark mode", "category": "preference"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["has_embedding"] and first["source"] == "manual"
    # Same fact again (different punctuation/case) merges instead of duplicating.
    r = await client.post(
        f"{API}/memories",
        json={"content": "user prefers DARK mode!", "category": "preference"},
        headers=h,
    )
    assert r.json()["id"] == first["id"] and r.json()["importance"] > first["importance"]
    await client.post(
        f"{API}/memories", json={"content": "User works at a bakery in Porto"}, headers=h
    )
    assert len(await memories(client, registered)) == 2
    assert len(await memories(client, registered, q="bakery")) == 1
    assert len(await memories(client, registered, q="100%_")) == 0  # wildcards are escaped
    assert len(await memories(client, registered, category="preference")) == 1

    r = await client.patch(
        f"{API}/memories/{first['id']}",
        json={"content": "User prefers light mode", "importance": 0.9, "ttl_days": 10},
        headers=h,
    )
    assert r.json()["content"] == "User prefers light mode" and r.json()["expires_at"]
    r = await client.patch(f"{API}/memories/{first['id']}", json={"clear_expiry": True}, headers=h)
    assert r.json()["expires_at"] is None

    # Another user sees none of it and can't touch it.
    other = (
        await client.post(
            f"{API}/auth/register",
            json={"username": "other", "email": "o@example.com", "password": "another long pass"},
        )
    ).json()
    assert await memories(client, other) == []
    assert (
        await client.delete(f"{API}/memories/{first['id']}", headers=bearer(other))
    ).status_code == 404

    export = (await client.get(f"{API}/memories/export", headers=h)).json()
    assert export["format"] == "mira-memories/1" and len(export["memories"]) == 2

    assert (
        await client.delete(f"{API}/memories", headers=h, params={"confirm": "yes"})
    ).status_code == 400
    r = await client.delete(f"{API}/memories", headers=h, params={"confirm": "delete-all-memories"})
    assert r.json() == {"deleted": 2}
    assert await db.scalar(select(AuditEvent).where(AuditEvent.event_type == "memory.deleted_all"))


async def test_works_without_embeddings(client, registered, fake):
    """Claude-only users have no embeddings API: memory falls back to exact/keyword matching."""
    await add_key(client, registered, "anthropic")
    h = bearer(registered)
    a = (
        await client.post(
            f"{API}/memories", json={"content": "User's dog is named Biscuit"}, headers=h
        )
    ).json()
    b = (
        await client.post(
            f"{API}/memories", json={"content": "user's dog is named biscuit."}, headers=h
        )
    ).json()
    assert a["id"] == b["id"] and not a["has_embedding"]
    found = (
        await client.get(
            f"{API}/memories/search", params={"q": "what is my dog called Biscuit"}, headers=h
        )
    ).json()
    assert [m["id"] for m in found] == [a["id"]]


async def test_explicit_memory_from_chat_is_recalled_later(client, registered, fake, embedder, app):
    await add_key(client, registered, "gemini")
    out = await chat(client, registered, "Remember that my sister's name is Ana")
    await app.state.memory.drain()
    saved = await memories(client, registered)
    assert [m["content"] for m in saved] == ["my sister's name is Ana"]
    assert saved[0]["source"] == "explicit" and saved[0]["source_message_id"] == out["id"]

    fake.calls.clear()
    await chat(client, registered, "When is my sister Ana's birthday again?")
    system = fake.calls[0][1].system
    assert "my sister's name is Ana" in system
    # Unrelated questions don't drag in unrelated memories.
    fake.calls.clear()
    await chat(client, registered, "Explain how volcanoes form")
    assert "Ana" not in fake.calls[0][1].system


async def test_model_extraction_and_confirmation(client, registered, fake, embedder, app):
    await add_key(client, registered, "gemini")
    extraction = json.dumps(
        {
            "memories": [
                {
                    "content": "User is building a MIRA voice assistant",
                    "category": "project",
                    "importance": 0.8,
                },
                {"content": "User's API key is sk-abc123", "category": "fact"},
            ]
        }
    )
    fake.script_for = lambda name, req: (
        Script(text=extraction) if req.system == service.EXTRACT_SYSTEM else None
    )
    await client.patch(
        f"{API}/settings", json={"privacy": {"confirm_memories": True}}, headers=bearer(registered)
    )
    await chat(client, registered, "I'm working on a voice assistant called MIRA")
    await app.state.memory.drain()
    pending = await memories(client, registered, status="pending")
    assert [m["content"] for m in pending] == ["User is building a MIRA voice assistant"]

    # Pending memories aren't used in answers until approved.
    fake.calls.clear()
    await chat(client, registered, "How is my voice assistant project MIRA going?")
    await app.state.memory.drain()
    assert "MIRA voice assistant" not in fake.calls[0][1].system
    r = await client.post(f"{API}/memories/{pending[0]['id']}/approve", headers=bearer(registered))
    assert r.json()["status"] == "active"
    fake.calls.clear()
    await chat(client, registered, "How is my voice assistant project MIRA going?")
    assert "User is building a MIRA voice assistant" in fake.calls[0][1].system

    # Small talk never reaches the extraction model.
    await app.state.memory.drain()
    fake.calls.clear()
    await chat(client, registered, "What's the weather like on Mars?")
    await app.state.memory.drain()
    assert all(req.system != service.EXTRACT_SYSTEM for _, req in fake.calls)


async def test_memory_disabled_and_provider_failure(client, registered, fake, embedder, app, db):
    await add_key(client, registered, "gemini")
    h = bearer(registered)
    await client.patch(f"{API}/settings", json={"privacy": {"memory_enabled": False}}, headers=h)
    await chat(client, registered, "Remember that I live in Ghent")
    await app.state.memory.drain()
    assert await memories(client, registered) == []

    await client.patch(f"{API}/settings", json={"privacy": {"memory_enabled": True}}, headers=h)
    embedder.fail = True
    await chat(client, registered, "Remember that I live in Ghent")
    await app.state.memory.drain()
    saved = await memories(client, registered)
    assert len(saved) == 1 and not saved[0]["has_embedding"]  # saved anyway, embedded later
    fake.calls.clear()
    await chat(client, registered, "Which city do I live in, Ghent?")  # keyword fallback
    assert "I live in Ghent" in fake.calls[0][1].system

    embedder.fail = False
    await chat(client, registered, "Anything new in Ghent?")
    row = await db.scalar(select(Memory))
    await db.refresh(row)
    assert row.embedding_model == "fake-embed-1"  # re-embedded once the provider was back


async def test_session_ttl_and_consolidate(client, registered, fake, embedder, app, db):
    await add_key(client, registered, "gemini")
    me = (await client.get(f"{API}/me", headers=bearer(registered))).json()
    async with app.state.sessionmaker() as s:
        sess = await service.save(
            s, embedder, me["id"], "User is cooking dinner tonight", "session"
        )
        assert sess.memory.expires_at is not None
        # Two near-identical memories written without dedup (e.g. imported) get consolidated.
        for imp in (0.4, 0.7):
            s.add(
                Memory(
                    user_id=me["id"],
                    category="fact",
                    content="User has two cats",
                    importance=imp,
                    embedding=(await embedder.embed(["User has two cats"]))[0],
                    embedding_model=embedder.model,
                )
            )
        await s.commit()
    r = await client.post(f"{API}/memories/consolidate", headers=bearer(registered))
    assert r.json() == {"expired": 0, "merged": 1}
    cats = await memories(client, registered, q="cats")
    assert (
        len(cats) == 1
        and cats[0]["importance"] == pytest.approx(0.75)
        and cats[0]["source"] == "merged"
    )


# ---- Obsidian vault ---------------------------------------------------------------------------


async def test_obsidian_vault_two_way_sync(client, registered, fake, embedder, app, tmp_path):
    app.state.settings.vault_roots = str(tmp_path)
    await add_key(client, registered, "gemini")
    h = bearer(registered)
    # Paths outside the allowed roots are refused.
    r = await client.patch(
        f"{API}/settings",
        json={"privacy": {"vault_enabled": True, "vault_path": "/etc"}},
        headers=h,
    )
    assert r.status_code == 400 and "MIRA_VAULT_ROOTS" in r.json()["detail"]
    vault_dir = tmp_path / "esh-vault"
    r = await client.patch(
        f"{API}/settings",
        json={"privacy": {"vault_enabled": True, "vault_path": str(vault_dir)}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    mem = (
        await client.post(
            f"{API}/memories",
            json={"content": "User prefers tea over coffee", "category": "preference"},
            headers=h,
        )
    ).json()
    await app.state.memory.drain()
    base = vault_dir / "MIRA Memory"
    note = base / "Preference" / "user-prefers-tea-over-coffee.md"
    assert note.exists()
    assert f"mira_id: {mem['id']}" in note.read_text()

    # Edited in Obsidian: the memory follows, and is re-embedded.
    note.write_text(note.read_text().replace("tea over coffee", "green tea over coffee"))
    calls = embedder.calls
    r = await client.post(f"{API}/memories/vault/sync", headers=h)
    assert r.json()["updated"] == 1 and embedder.calls > calls
    assert (await memories(client, registered))[0][
        "content"
    ] == "User prefers green tea over coffee"

    # A note written by hand in a category folder becomes a memory with an id written back.
    (base / "Project").mkdir()
    hand = base / "Project" / "garden.md"
    hand.write_text("Building a raised vegetable garden this spring\n")
    r = await client.post(f"{API}/memories/vault/sync", headers=h)
    assert r.json()["imported"] == 1
    assert "mira_id:" in hand.read_text() and "category: project" in hand.read_text()
    assert len(await memories(client, registered, category="project")) == 1

    # Deleted in Obsidian -> deleted in MIRA.
    hand.unlink()
    assert (await client.post(f"{API}/memories/vault/sync", headers=h)).json()[
        "deleted_memories"
    ] == 1
    assert await memories(client, registered, category="project") == []

    # Deleted in MIRA -> note removed.
    await client.delete(f"{API}/memories/{mem['id']}", headers=h)
    await app.state.memory.drain()
    assert not note.exists()

    status = (await client.get(f"{API}/memories/vault", headers=h)).json()
    assert status["enabled"] and status["path"] == str(vault_dir.resolve())


async def test_vault_poll_skips_unchanged(app, client, registered, fake, embedder, tmp_path):
    app.state.settings.vault_roots = str(tmp_path)
    h = bearer(registered)
    await client.patch(f"{API}/settings", json={"privacy": {"vault_enabled": True}}, headers=h)
    await app.state.memory.drain()
    rt = app.state.memory
    seen = []
    original = rt.sync_vault

    async def counting(user_id, quiet=False):
        seen.append(user_id)
        return await original(user_id, quiet)

    rt.sync_vault = counting
    await rt.poll_vaults_once()
    assert seen == []  # nothing changed since the sync triggered by enabling it
    me = (await client.get(f"{API}/me", headers=h)).json()
    folder = tmp_path / me["id"] / "MIRA Memory" / "Fact"
    folder.mkdir(parents=True)
    (folder / "x.md").write_text("User keeps bees")
    await rt.poll_vaults_once()
    assert len(seen) == 1
