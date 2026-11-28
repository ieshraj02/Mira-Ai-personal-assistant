"""Phase 4/5: voice lists, TTS/STT routing, voice packs (with consent), wake-word files."""

import io
import json
import zipfile

import pytest
from sqlalchemy import select

from app.models import AuditEvent
from app.voice.packs import PackError, import_pack, parse_manifest
from app.voice.sentences import split_sentences
from app.voice.service import Audio, pcm_to_wav
from tests.conftest import add_key, bearer

API = "/api/v1"


class FakeEngine:
    def __init__(self, provider, calls):
        self.provider, self.calls = provider, calls

    async def synthesize(self, text, voice, speed, style=None):
        self.calls.append(("tts", self.provider, text, voice, speed, style))
        return Audio(b"ID3fake-mp3", "audio/mpeg")

    async def transcribe(self, data, filename, mime):
        self.calls.append(("stt", self.provider, len(data), mime))
        return "turn on the lights"


class FakePiper:
    def __init__(self, calls):
        self.calls = calls

    def available(self):
        return True

    def synthesize(self, directory, manifest, text, speed):
        self.calls.append(("piper", manifest.name, text))
        return pcm_to_wav(b"\x00\x00" * 100)


@pytest.fixture
def voice_calls(app):
    calls: list = []

    class Factory:
        piper = FakePiper(calls)

        def make(self, provider, key, available, chat_model):
            return FakeEngine(provider, calls)

    app.state.voice = Factory()
    return calls


def make_pack(manifest: dict, files: dict[str, bytes] | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        for name, data in (files or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


PIPER = {
    "format": "mira-voice-pack/1",
    "name": "Aurora",
    "engine": "piper",
    "gender": "feminine",
    "model": "v.onnx",
    "config": "v.onnx.json",
    "license": "CC-BY 4.0, recorded by a consenting volunteer",
}


def test_manifest_validation():
    parse_manifest(json.dumps(PIPER).encode())
    with pytest.raises(PackError, match="format"):
        parse_manifest(json.dumps({**PIPER, "format": "x"}).encode())
    with pytest.raises(PackError, match="engine"):
        parse_manifest(json.dumps({**PIPER, "engine": "magic"}).encode())
    with pytest.raises(PackError, match="model"):
        parse_manifest(json.dumps({k: v for k, v in PIPER.items() if k != "model"}).encode())
    with pytest.raises(PackError, match="voice_id"):
        parse_manifest(json.dumps({**PIPER, "engine": "elevenlabs", "voice_id": "../x y"}).encode())


def test_pack_import_rejects_unsafe_zips(tmp_path):
    with pytest.raises(PackError, match="missing"):
        import_pack(make_pack(PIPER), tmp_path)
    evil = make_pack(PIPER, {"v.onnx": b"x", "v.onnx.json": b"{}", "../../etc/passwd": b"x"})
    with pytest.raises(PackError, match="unsafe"):
        import_pack(evil, tmp_path)
    exe = make_pack(PIPER, {"v.onnx": b"x", "v.onnx.json": b"{}", "run.exe": b"MZ"})
    with pytest.raises(PackError, match="not allowed"):
        import_pack(exe, tmp_path)
    with pytest.raises(PackError, match="zip"):
        import_pack(b"not a zip", tmp_path)
    assert list(tmp_path.iterdir()) == []  # nothing left behind


async def upload(client, tokens, data, **form):
    return await client.post(
        f"{API}/voice/packs",
        files={"file": ("pack.zip", data, "application/zip")},
        data={k: str(v).lower() if isinstance(v, bool) else v for k, v in form.items()},
        headers=bearer(tokens),
    )


async def test_pack_import_and_local_synthesis(client, registered, voice_calls, app, tmp_path):
    app.state.settings.data_dir = str(tmp_path)
    r = await upload(client, registered, make_pack(PIPER, {"v.onnx": b"x", "v.onnx.json": b"{}"}))
    assert r.status_code == 201, r.text
    pack_id = r.json()["id"]
    voices = (await client.get(f"{API}/voice/voices", headers=bearer(registered))).json()
    assert voices["providers"]["pack"]["voices"][0]["gender"] == "feminine"
    r = await client.post(
        f"{API}/voice/tts",
        json={"text": "Hello", "provider": "pack", "voice_id": pack_id},
        headers=bearer(registered),
    )
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert voice_calls == [("piper", "Aurora", "Hello")]
    assert (
        await client.delete(f"{API}/voice/packs/{pack_id}", headers=bearer(registered))
    ).status_code == 204
    assert not any((tmp_path / "voicepacks").rglob("*.onnx"))


async def test_real_person_voice_requires_consent(
    client, registered, voice_calls, app, tmp_path, db
):
    app.state.settings.data_dir = str(tmp_path)
    clone = {
        "format": "mira-voice-pack/1",
        "name": "Grandma",
        "engine": "elevenlabs",
        "voice_id": "abc123",
        "real_person": True,
    }
    r = await upload(client, registered, make_pack(clone))
    assert r.status_code == 400 and "permission" in r.json()["detail"]
    r = await upload(client, registered, make_pack(clone), consent_confirmed=True)
    assert r.status_code == 400  # speaker name also required
    r = await upload(
        client, registered, make_pack(clone), consent_confirmed=True, consent_speaker="Rosa Diaz"
    )
    assert r.status_code == 201
    packs = (await client.get(f"{API}/voice/packs", headers=bearer(registered))).json()
    assert packs[0]["real_person"] is True
    ev = await db.scalar(select(AuditEvent).where(AuditEvent.event_type == "voice.pack_imported"))
    assert "Rosa Diaz" in ev.description
    # Synthesis goes to the user's ElevenLabs account; needs that key.
    r = await client.post(
        f"{API}/voice/tts",
        json={"text": "Hi", "provider": "pack", "voice_id": r.json()["id"]},
        headers=bearer(registered),
    )
    assert r.status_code == 400 and "elevenlabs" in r.json()["detail"]


async def test_voice_lists_only_configured_providers(client, registered, fake):
    v = (await client.get(f"{API}/voice/voices", headers=bearer(registered))).json()
    assert v["providers"]["openai"]["voices"] == [] and v["providers"]["openai"]["unavailable"]
    await add_key(client, registered, "gemini")
    await add_key(client, registered, "openai")
    v = (await client.get(f"{API}/voice/voices", headers=bearer(registered))).json()
    gem = {x["id"]: x for x in v["providers"]["gemini"]["voices"]}
    assert gem["Sulafat"]["description"] == "Warm" and gem["Sulafat"]["gender"] == "unknown"
    oa = [x["id"] for x in v["providers"]["openai"]["voices"]]
    assert "marin" in oa and all(
        x["gender"] == "unknown" for x in v["providers"]["openai"]["voices"]
    )
    assert {s["label"] for s in v["styles"]} >= {"Warm and Natural", "Clear and Energetic"}


async def test_tts_and_stt_use_selected_provider(client, registered, fake, voice_calls):
    r = await client.post(
        f"{API}/voice/tts",
        json={"text": "Hi", "provider": "openai", "voice_id": "marin"},
        headers=bearer(registered),
    )
    assert r.status_code == 400  # no key
    await add_key(client, registered, "openai")
    r = await client.post(
        f"{API}/voice/tts",
        json={
            "text": "Hi",
            "provider": "openai",
            "voice_id": "marin",
            "speed": 1.2,
            "style": "warm_natural",
        },
        headers=bearer(registered),
    )
    assert r.status_code == 200 and r.content == b"ID3fake-mp3"
    assert voice_calls[-1] == ("tts", "openai", "Hi", "marin", 1.2, "warm_natural")
    r = await client.post(
        f"{API}/voice/stt",
        files={"audio": ("s.webm", b"\x1a\x45\xdf\xa3" * 10, "audio/webm")},
        data={"provider": "openai"},
        headers=bearer(registered),
    )
    assert r.json() == {"text": "turn on the lights"}


async def test_wake_word_files_and_access_key(client, registered, fake, db):
    r = await client.post(
        f"{API}/wake/keywords",
        files={"file": ("hey-nova.ppn", b"\x01" * 2000, "application/octet-stream")},
        data={"platform": "web", "phrase": "Hey Nova"},
        headers=bearer(registered),
    )
    assert r.status_code == 201
    r = await client.get(f"{API}/wake/keywords/web/file", headers=bearer(registered))
    assert r.content == b"\x01" * 2000
    assert (
        await client.get(f"{API}/wake/access-key", headers=bearer(registered))
    ).status_code == 404
    await add_key(client, registered, "picovoice", "pv-access-key-1")
    r = await client.get(f"{API}/wake/access-key", headers=bearer(registered))
    assert r.json() == {"access_key": "pv-access-key-1"}
    assert await db.scalar(
        select(AuditEvent).where(AuditEvent.event_type == "wake.access_key_issued")
    )
    bad = await client.post(
        f"{API}/wake/keywords",
        files={"file": ("x.txt", b"\x01" * 2000, "text/plain")},
        data={"platform": "web", "phrase": "Hey"},
        headers=bearer(registered),
    )
    assert bad.status_code == 400


def test_sentence_split_helper():
    assert split_sentences("Hello there. How are you? Fine") == [
        "Hello there.",
        "How are you?",
        "Fine",
    ]
