"""The free built-in brain (Ollama): chat with no API keys, first-run download, last fallback.

Ollama itself is simulated with httpx.MockTransport speaking its documented REST API
(/api/tags, /api/pull and streaming /api/chat); no real model runs in these tests.
"""

import json

import httpx
import pytest

from app.ai.factory import ProviderFactory
from app.ai.local_brain import LocalBrain
from app.ai.local_provider import OllamaProvider
from app.ai.orchestrator import LOCAL_NOTE
from app.ai.types import ChatMessage, Done, GenerateRequest, ProviderError, TextDelta
from tests.conftest import add_key, bearer
from tests.fakes import FakeFactory, Script

API = "/api/v1"


class FakeOllama:
    def __init__(self, models=("llama3.2:3b",), reply=("Hi", " there!")):
        self.models = list(models)
        self.reply = reply
        self.chats: list[dict] = []
        self.pulls: list[str] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("connection refused")
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m} for m in self.models]})
        if request.url.path == "/api/pull":
            name = json.loads(request.content)["model"]
            self.pulls.append(name)
            self.models.append(name)
            lines = [
                {"status": "pulling manifest"},
                {"status": "downloading", "total": 100, "completed": 50},
                {"status": "downloading", "total": 100, "completed": 100},
                {"status": "success"},
            ]
            return httpx.Response(200, text="\n".join(json.dumps(x) for x in lines))
        if request.url.path == "/api/chat":
            body = json.loads(request.content)
            self.chats.append(body)
            if body["model"] not in self.models:
                return httpx.Response(404, json={"error": "model not found"})
            lines = [
                {"message": {"role": "assistant", "content": p}, "done": False} for p in self.reply
            ]
            lines.append({"done": True, "prompt_eval_count": 42, "eval_count": 7})
            return httpx.Response(200, text="\n".join(json.dumps(x) for x in lines))
        return httpx.Response(404)


def brain(settings, ollama: FakeOllama) -> LocalBrain:
    settings.local_llm_url = "http://ollama.test:11434"
    return LocalBrain(settings, transport=httpx.MockTransport(ollama))


async def test_provider_streams_ollama_chat(settings):
    ollama = FakeOllama()
    p = OllamaProvider("http://o.test", "llama3.2:3b", httpx.MockTransport(ollama))
    req = GenerateRequest(model="x", system="Be kind.", messages=[ChatMessage("user", "hello")])
    events = [e async for e in p.stream(req)]
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Hi", " there!"]
    done = events[-1]
    assert isinstance(done, Done) and done.completion.text == "Hi there!"
    assert (done.completion.input_tokens, done.completion.output_tokens) == (42, 7)
    sent = ollama.chats[0]
    assert sent["messages"][0] == {"role": "system", "content": "Be kind."}
    assert sent["stream"] is True and sent["keep_alive"] == "10m"


async def test_provider_reports_missing_model_and_unreachable():
    ollama = FakeOllama(models=())
    p = OllamaProvider("http://o.test", "llama3.2:3b", httpx.MockTransport(ollama))
    req = GenerateRequest(model="x", system="", messages=[ChatMessage("user", "hi")])
    with pytest.raises(ProviderError) as e:
        [x async for x in p.stream(req)]
    assert e.value.kind == "model_not_found"
    ollama.down = True
    with pytest.raises(ProviderError) as e:
        await p.list_models()
    assert e.value.kind == "unavailable"


async def test_first_run_pulls_the_model(settings):
    ollama = FakeOllama(models=())
    b = brain(settings, ollama)
    assert not b.ready
    assert await b.ensure_model() is True
    assert ollama.pulls == ["llama3.2:3b"] and b.ready and b.progress is None
    assert b.status()["available"] is True
    # Already there: no second download.
    await b.ensure_model()
    assert ollama.pulls == ["llama3.2:3b"]


async def test_status_explains_when_ollama_is_missing(settings):
    ollama = FakeOllama()
    ollama.down = True
    b = brain(settings, ollama)
    assert await b.ensure_model() is False
    s = b.status()
    assert not s["available"] and "Ollama" in s["reason"]
    settings.local_llm_url = ""
    assert "turned off" in LocalBrain(settings).status()["reason"]


async def test_chat_with_no_keys_uses_built_in_model(client, registered, app):
    ollama = FakeOllama(reply=("Paris", " is lovely."))
    b = brain(app.state.settings, ollama)
    await b.refresh()
    factory = ProviderFactory(b)
    app.state.local_brain = b
    app.state.providers = app.state.orchestrator.factory = factory
    h = bearer(registered)

    caps = {c["id"]: c for c in (await client.get(f"{API}/capabilities", headers=h)).json()}
    assert caps["chat"]["available"] and caps["local_brain"]["available"]
    assert "basic answers" in caps["local_brain"]["label"]

    r = await client.post(f"{API}/chat", json={"text": "Tell me about Paris"}, headers=h)
    assert r.status_code == 200, r.text
    msg = r.json()
    assert msg["provider"] == "local" and msg["content"] == "Paris is lovely."
    assert msg["model"] == "llama3.2:3b"
    assert msg["meta"]["route"]["providers"] == ["local"]
    assert "built-in model" in msg["meta"]["route"]["limited"]
    assert LOCAL_NOTE in ollama.chats[0]["messages"][0]["content"]


async def test_no_keys_and_no_ollama_explains_both_options(client, registered):
    r = await client.post(f"{API}/chat", json={"text": "hi"}, headers=bearer(registered))
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert "API key" in detail and "Ollama" in detail


class LocalFake(FakeFactory):
    def local_ready(self) -> bool:
        return True


async def test_built_in_model_is_the_last_fallback(client, registered, app):
    fake = LocalFake()
    app.state.providers = app.state.orchestrator.factory = fake
    await add_key(client, registered, "gemini")
    fake.scripts["gemini"] = Script(error="unavailable")
    fake.scripts["local"] = Script("Offline answer.")
    r = await client.post(f"{API}/chat", json={"text": "hello"}, headers=bearer(registered))
    assert r.status_code == 200, r.text
    msg = r.json()
    assert msg["provider"] == "local" and msg["meta"]["fallback_from"] == "gemini"
    # Manual "Gemini only" mode never falls back to the local model.
    r = await client.post(
        f"{API}/chat", json={"text": "hello", "mode": "gemini"}, headers=bearer(registered)
    )
    assert r.status_code != 200
