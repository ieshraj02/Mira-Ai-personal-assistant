"""Adapter tests against stubbed SDK clients (shapes copied from the official SDK types).

These check request construction, streaming, usage extraction, citations and error mapping.
They do not prove the live APIs accept the requests: that is tests/live (needs real keys).
"""

from types import SimpleNamespace as NS

import anthropic
import httpx2
import pytest
from google.genai import errors as genai_errors

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.anthropic_provider import map_error as map_anthropic
from app.ai.gemini_provider import GeminiProvider
from app.ai.gemini_provider import map_error as map_gemini
from app.ai.types import ChatMessage, Done, GenerateRequest, ProviderError, TextDelta

REQ = GenerateRequest(
    model="m", system="sys", messages=[ChatMessage("user", "hi")], web_search=True
)


class _AnthropicStream:
    def __init__(self, final, texts):
        self.final, self.texts = final, texts

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    @property
    def text_stream(self):
        async def gen():
            for t in self.texts:
                yield t

        return gen()

    async def get_final_message(self):
        return self.final


def _anthropic_client(final, texts, captured):
    def stream(**kwargs):
        captured.update(kwargs)
        return _AnthropicStream(final, texts)

    return NS(beta=NS(messages=NS(stream=stream)))


async def _collect(gen):
    return [e async for e in gen]


async def test_anthropic_stream_and_request_shape():
    final = NS(
        stop_reason="end_turn",
        model="claude-opus-5-5",
        content=[NS(type="thinking", thinking=""), NS(type="text", text="Hello world")],
        usage=NS(input_tokens=12, output_tokens=3),
    )
    captured: dict = {}
    p = AnthropicProvider("k", client=_anthropic_client(final, ["Hello", " world"], captured))
    events = await _collect(p.stream(REQ))
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Hello", " world"]
    done = events[-1]
    assert isinstance(done, Done)
    assert (done.completion.text, done.completion.input_tokens) == ("Hello world", 12)
    assert captured["thinking"] == {"type": "adaptive"}
    assert captured["output_config"] == {"effort": "medium"}
    assert captured["system"] == "sys"
    assert captured["messages"] == [{"role": "user", "content": "hi"}]
    assert captured["fallbacks"] == "default"
    assert "temperature" not in captured  # rejected by current Claude models


async def test_anthropic_refusal_is_reported():
    final = NS(
        stop_reason="refusal", model="m", content=[], usage=NS(input_tokens=1, output_tokens=0)
    )
    p = AnthropicProvider("k", client=_anthropic_client(final, [], {}))
    with pytest.raises(ProviderError) as exc:
        await _collect(p.stream(REQ))
    assert exc.value.kind == "refusal" and not exc.value.can_fallback


def _resp(code):
    return httpx2.Response(code, request=httpx2.Request("POST", "https://api.anthropic.com"))


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (anthropic.AuthenticationError("x", response=_resp(401), body=None), "auth"),
        (anthropic.RateLimitError("x", response=_resp(429), body=None), "rate_limit"),
        (anthropic.NotFoundError("x", response=_resp(404), body=None), "model_not_found"),
        (anthropic.InternalServerError("x", response=_resp(500), body=None), "unavailable"),
        (anthropic.BadRequestError("x", response=_resp(400), body=None), "bad_request"),
    ],
)
def test_anthropic_error_mapping(exc, kind):
    assert map_anthropic(exc).kind == kind


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        (401, "auth"),
        (403, "auth"),
        (404, "model_not_found"),
        (429, "rate_limit"),
        (503, "unavailable"),
    ],
)
def test_gemini_error_mapping(code, kind):
    exc = genai_errors.APIError(code, {"error": {"message": "x", "status": "X"}})
    assert map_gemini(exc).kind == kind


def _gemini_chunk(text, grounding=None, usage=None, finish=None):
    cand = NS(
        grounding_metadata=grounding,
        finish_reason=NS(name=finish) if finish else None,
    )
    return NS(text=text, candidates=[cand], usage_metadata=usage, model_version="gemini-3.5-flash")


def _gemini_client(chunks, captured):
    async def generate_content_stream(**kwargs):
        captured.update(kwargs)

        async def gen():
            for c in chunks:
                yield c

        return gen()

    return NS(aio=NS(models=NS(generate_content_stream=generate_content_stream)))


async def test_gemini_grounding_citations_and_usage():
    meta = NS(
        web_search_queries=["ev sales 2026"],
        grounding_chunks=[
            NS(web=NS(uri="https://a.example/1", title="A")),
            NS(web=NS(uri="https://a.example/1", title="A")),  # duplicate collapses
            NS(web=NS(uri="https://b.example/2", title="B")),
        ],
    )
    usage = NS(prompt_token_count=40, candidates_token_count=9, thoughts_token_count=5)
    captured: dict = {}
    p = GeminiProvider(
        "k",
        client=_gemini_client(
            [_gemini_chunk("EV sales ", meta), _gemini_chunk("rose.", None, usage, "STOP")],
            captured,
        ),
    )
    events = await _collect(p.stream(REQ))
    done = events[-1].completion
    assert done.text == "EV sales rose."
    assert [c.url for c in done.citations] == ["https://a.example/1", "https://b.example/2"]
    assert done.search_queries == ["ev sales 2026"]
    assert (done.input_tokens, done.output_tokens) == (40, 14)
    cfg = captured["config"]
    assert cfg.system_instruction == "sys"
    assert cfg.tools[0].google_search is not None


async def test_gemini_safety_block_is_refusal():
    p = GeminiProvider("k", client=_gemini_client([_gemini_chunk(None, finish="SAFETY")], {}))
    with pytest.raises(ProviderError) as exc:
        await _collect(p.stream(REQ))
    assert exc.value.kind == "refusal"
