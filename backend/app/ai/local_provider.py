"""The built-in brain: a small open model served by Ollama on the same machine (free, offline).

It lets MIRA hold a conversation with no API keys at all. It is far less capable than Claude
or Gemini (no web search, weaker reasoning), and the UI says so whenever it answers.
Ollama's REST API: POST /api/chat streams newline-delimited JSON; GET /api/tags lists models.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from app.ai.types import (
    Completion,
    Done,
    GenerateRequest,
    ProviderError,
    StreamEvent,
    TextDelta,
)

NAME = "local"


class OllamaProvider:
    name = NAME

    def __init__(
        self, base_url: str, model: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.transport = transport

    def _client(self, timeout: float | None = 10.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            transport=self.transport,
            timeout=httpx.Timeout(timeout, connect=5.0),
            trust_env=False,  # always local; never send through a proxy
        )

    async def list_models(self) -> list[str]:
        try:
            async with self._client() as c:
                r = await c.get("/api/tags")
                r.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderError(NAME, "unavailable", f"Ollama isn't reachable: {exc}") from exc
        return [m.get("name", "") for m in r.json().get("models", [])]

    async def stream(self, req: GenerateRequest) -> AsyncIterator[StreamEvent]:
        messages = [{"role": "system", "content": req.system}] + [
            {"role": m.role, "content": m.content} for m in req.messages
        ]
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            # Unload after 10 idle minutes so RAM and CPU are free when MIRA isn't in use.
            "keep_alive": "10m",
            "options": {"num_ctx": 4096, "num_predict": min(req.max_tokens, 1024)},
        }
        text: list[str] = []
        prompt_tokens = output_tokens = 0
        try:
            async with self._client(timeout=None) as c:
                async with c.stream("POST", "/api/chat", json=body) as r:
                    if r.status_code == 404:
                        raise ProviderError(
                            NAME, "model_not_found", f"{self.model} isn't downloaded yet"
                        )
                    if r.status_code >= 400:
                        detail = (await r.aread()).decode(errors="replace")[:200]
                        raise ProviderError(NAME, "unavailable", f"Ollama error: {detail}")
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        data = json.loads(line)
                        if data.get("error"):
                            raise ProviderError(NAME, "unavailable", str(data["error"]))
                        piece = (data.get("message") or {}).get("content") or ""
                        if piece:
                            text.append(piece)
                            yield TextDelta(piece)
                        if data.get("done"):
                            prompt_tokens = data.get("prompt_eval_count") or 0
                            output_tokens = data.get("eval_count") or 0
        except httpx.HTTPError as exc:
            raise ProviderError(NAME, "unavailable", f"Ollama isn't reachable: {exc}") from exc
        yield Done(
            Completion(
                provider=NAME,
                model=self.model,
                text="".join(text),
                input_tokens=prompt_tokens,
                output_tokens=output_tokens,
            )
        )
