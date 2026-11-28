"""Real API integration tests. Skipped unless you provide keys:

    MIRA_LIVE_ANTHROPIC_KEY=... MIRA_LIVE_GEMINI_KEY=... MIRA_LIVE_OPENAI_KEY=... \
        uv run pytest tests/live -v

These call the real services and cost a little money. They are the only tests that prove an
integration works end to end; until they pass with your keys, treat that provider as untested.
"""

import os

import pytest

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.gemini_provider import GeminiProvider
from app.ai.types import ChatMessage, Done, GenerateRequest
from app.core.config import Settings

S = Settings()
ANTHROPIC = os.environ.get("MIRA_LIVE_ANTHROPIC_KEY")
GEMINI = os.environ.get("MIRA_LIVE_GEMINI_KEY")
OPENAI = os.environ.get("MIRA_LIVE_OPENAI_KEY")


async def _final(provider, req):
    async for ev in provider.stream(req):
        if isinstance(ev, Done):
            return ev.completion
    raise AssertionError("no final event")


@pytest.mark.skipif(not ANTHROPIC, reason="MIRA_LIVE_ANTHROPIC_KEY not set")
async def test_claude_live():
    p = AnthropicProvider(ANTHROPIC)
    assert S.default_claude_model in await p.list_models()
    c = await _final(
        p,
        GenerateRequest(
            model=S.default_claude_model,
            system="Reply with exactly one word.",
            messages=[ChatMessage("user", "Say hello")],
            max_tokens=2000,
            effort="low",
        ),
    )
    assert c.text.strip() and c.input_tokens > 0 and c.output_tokens > 0


@pytest.mark.skipif(not GEMINI, reason="MIRA_LIVE_GEMINI_KEY not set")
async def test_gemini_live_with_search_grounding():
    p = GeminiProvider(GEMINI)
    assert S.default_gemini_model in await p.list_models()
    c = await _final(
        p,
        GenerateRequest(
            model=S.default_gemini_model,
            system="Answer briefly.",
            messages=[ChatMessage("user", "What is today's top science headline?")],
            web_search=True,
            max_tokens=1000,
        ),
    )
    assert c.text.strip()
    assert c.citations, "expected Google Search grounding citations"
    assert all(x.url.startswith("http") for x in c.citations)


@pytest.mark.skipif(not GEMINI, reason="MIRA_LIVE_GEMINI_KEY not set")
async def test_gemini_embedding_live():
    from app.memory.embeddings import GeminiEmbedder

    vecs = await GeminiEmbedder(GEMINI, S.default_gemini_embedding_model).embed(["hello"])
    assert len(vecs[0]) == S.embedding_dimensions


@pytest.mark.skipif(not OPENAI, reason="MIRA_LIVE_OPENAI_KEY not set")
async def test_openai_tts_live():
    from app.voice.service import OpenAIVoice

    audio = await OpenAIVoice(OPENAI).synthesize("Hello from MIRA.", "alloy", 1.0)
    assert audio.data[:4] in (b"ID3\x04", b"ID3\x03") or len(audio.data) > 1000
