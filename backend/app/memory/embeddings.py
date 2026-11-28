"""Embedding providers for semantic memory. Output is always EMBEDDING_DIMENSIONS, L2-normalised."""

from __future__ import annotations

import math
from typing import Protocol

import openai
from google import genai
from google.genai import types

from app.ai.types import ProviderError
from app.models.memory import EMBEDDING_DIMENSIONS


class Embedder(Protocol):
    model: str

    async def embed(self, texts: list[str], query: bool = False) -> list[list[float]]: ...


def normalise(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class GeminiEmbedder:
    def __init__(self, api_key: str, model: str, client: genai.Client | None = None) -> None:
        self.client = client or genai.Client(api_key=api_key)
        self.model = model

    async def embed(self, texts: list[str], query: bool = False) -> list[list[float]]:
        from app.ai.gemini_provider import map_error

        try:
            resp = await self.client.aio.models.embed_content(
                model=self.model,
                contents=texts,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
                    output_dimensionality=EMBEDDING_DIMENSIONS,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc
        # Reduced-dimension Gemini embeddings must be normalised before cosine comparisons.
        return [normalise(list(e.values)) for e in resp.embeddings]


class OpenAIEmbedder:
    def __init__(self, api_key: str, model: str) -> None:
        self.client = openai.AsyncOpenAI(api_key=api_key, max_retries=2, timeout=30)
        self.model = model

    async def embed(self, texts: list[str], query: bool = False) -> list[list[float]]:
        from app.voice.openai_voice import map_error

        try:
            resp = await self.client.embeddings.create(
                model=self.model, input=texts, dimensions=EMBEDDING_DIMENSIONS
            )
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc
        return [normalise(d.embedding) for d in resp.data]


def unavailable(exc: ProviderError) -> bool:
    return exc.kind in ("unavailable", "timeout", "rate_limit")
