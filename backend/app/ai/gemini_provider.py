"""Gemini via the official Google Gen AI SDK, with optional Google Search grounding."""

from collections.abc import AsyncIterator

from google import genai
from google.genai import errors, types

from app.ai.types import (
    Citation,
    Completion,
    Done,
    GenerateRequest,
    ProviderError,
    StreamEvent,
    TextDelta,
)


def map_error(exc: Exception) -> ProviderError:
    p = "gemini"
    if isinstance(exc, errors.APIError):
        code = getattr(exc, "code", 0) or 0
        if code in (401, 403):
            return ProviderError(p, "auth", "API key rejected by Google")
        if code == 404:
            return ProviderError(p, "model_not_found", "Model not found or not available")
        if code == 429:
            return ProviderError(p, "rate_limit", "Gemini rate limit or quota reached")
        if code >= 500:
            return ProviderError(p, "unavailable", f"Gemini error {code}")
        if code == 400 and "API key" in str(exc):
            return ProviderError(p, "auth", "API key not valid")
        return ProviderError(p, "bad_request", f"Gemini rejected the request ({code})")
    if isinstance(exc, TimeoutError):
        return ProviderError(p, "timeout", "Gemini request timed out")
    return ProviderError(p, "unavailable", type(exc).__name__)


def _collect_grounding(meta, citations: dict[str, Citation], queries: list[str]) -> None:
    if meta is None:
        return
    for q in meta.web_search_queries or []:
        if q not in queries:
            queries.append(q)
    for chunk in meta.grounding_chunks or []:
        web = getattr(chunk, "web", None)
        if web is not None and web.uri and web.uri not in citations:
            citations[web.uri] = Citation(url=web.uri, title=web.title)


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, client: genai.Client | None = None) -> None:
        self.client = client or genai.Client(api_key=api_key)

    async def list_models(self) -> list[str]:
        try:
            pager = await self.client.aio.models.list()
            ids = []
            async for m in pager:
                ids.append(m.name.removeprefix("models/"))
            return ids
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc

    async def stream(self, req: GenerateRequest) -> AsyncIterator[StreamEvent]:
        contents = [
            types.Content(
                role="model" if m.role == "assistant" else "user",
                parts=[types.Part(text=m.content)],
            )
            for m in req.messages
        ]
        config = types.GenerateContentConfig(
            system_instruction=req.system,
            max_output_tokens=req.max_tokens,
            tools=[types.Tool(google_search=types.GoogleSearch())] if req.web_search else None,
        )
        parts: list[str] = []
        citations: dict[str, Citation] = {}
        queries: list[str] = []
        usage = None
        model = req.model
        try:
            stream = await self.client.aio.models.generate_content_stream(
                model=req.model, contents=contents, config=config
            )
            async for chunk in stream:
                if chunk.usage_metadata is not None:
                    usage = chunk.usage_metadata
                if chunk.model_version:
                    model = chunk.model_version
                for cand in chunk.candidates or []:
                    _collect_grounding(cand.grounding_metadata, citations, queries)
                    if cand.finish_reason and cand.finish_reason.name in (
                        "SAFETY",
                        "PROHIBITED_CONTENT",
                        "BLOCKLIST",
                    ):
                        raise ProviderError(self.name, "refusal", "Gemini declined this request")
                text = chunk.text if chunk.candidates else None
                if text:
                    parts.append(text)
                    yield TextDelta(text)
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc

        out_tokens = 0
        if usage is not None:
            out_tokens = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        yield Done(
            Completion(
                provider=self.name,
                model=model,
                text="".join(parts),
                input_tokens=(usage.prompt_token_count or 0) if usage else 0,
                output_tokens=out_tokens,
                citations=list(citations.values()),
                search_queries=queries,
            )
        )
