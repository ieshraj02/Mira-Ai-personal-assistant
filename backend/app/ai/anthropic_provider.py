"""Claude via the official Anthropic Python SDK (Messages API, streaming)."""

from collections.abc import AsyncIterator

import anthropic

from app.ai.types import (
    Completion,
    Done,
    GenerateRequest,
    ProviderError,
    StreamEvent,
    TextDelta,
    ToolTurn,
)

# Server-side refusal fallback (beta): when a safety classifier declines, the API retries on a
# suitable fallback model instead of returning a refusal.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def map_error(exc: Exception) -> ProviderError:
    p = "anthropic"
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return ProviderError(p, "auth", "API key rejected by Anthropic")
    if isinstance(exc, anthropic.NotFoundError):
        return ProviderError(p, "model_not_found", "Model not found or not available to this key")
    if isinstance(exc, anthropic.RateLimitError):
        return ProviderError(p, "rate_limit", "Anthropic rate limit reached")
    if isinstance(exc, anthropic.APITimeoutError):
        return ProviderError(p, "timeout", "Anthropic request timed out")
    if isinstance(exc, anthropic.APIConnectionError):
        return ProviderError(p, "unavailable", "Could not reach Anthropic")
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code == 402:
            return ProviderError(p, "billing", "Anthropic billing problem on this key")
        if exc.status_code >= 500:
            return ProviderError(p, "unavailable", f"Anthropic error {exc.status_code}")
        return ProviderError(
            p, "bad_request", f"Anthropic rejected the request ({exc.status_code})"
        )
    return ProviderError(p, "unavailable", type(exc).__name__)


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, client: anthropic.AsyncAnthropic | None = None) -> None:
        self.client = client or anthropic.AsyncAnthropic(
            api_key=api_key, max_retries=2, timeout=180.0
        )

    async def list_models(self) -> list[str]:
        try:
            page = await self.client.models.list(limit=100)
            return [m.id for m in page.data]
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc

    async def stream(self, req: GenerateRequest) -> AsyncIterator[StreamEvent]:
        messages = [{"role": m.role, "content": m.content} for m in req.messages]
        try:
            async with self.client.beta.messages.stream(
                model=req.model,
                max_tokens=req.max_tokens,
                system=req.system,
                messages=messages,
                thinking={"type": "adaptive"},
                output_config={"effort": req.effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            ) as stream:
                async for text in stream.text_stream:
                    yield TextDelta(text)
                final = await stream.get_final_message()
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc

        if final.stop_reason == "refusal":
            raise ProviderError(self.name, "refusal", "Claude declined this request")
        text = "".join(b.text for b in final.content if b.type == "text")
        yield Done(
            Completion(
                provider=self.name,
                model=final.model,
                text=text,
                input_tokens=final.usage.input_tokens,
                output_tokens=final.usage.output_tokens,
            )
        )

    async def tool_turn(
        self,
        model: str,
        system: str,
        messages: list[dict],
        tools: list[dict],
        effort: str = "medium",
        max_tokens: int = 16000,
    ) -> ToolTurn:
        """One step of a tool-using conversation. Content blocks (including thinking blocks,
        which must be sent back unchanged) are returned as plain dicts so the transcript can be
        stored and resumed later, e.g. after the user approves an action."""
        for attempt in range(2):
            try:
                async with self.client.messages.stream(
                    model=model,
                    max_tokens=max_tokens,
                    system=system,
                    messages=messages,
                    tools=tools,
                    thinking={"type": "adaptive"},
                    output_config={"effort": effort},
                ) as stream:
                    final = await stream.get_final_message()
                break
            except ValueError:
                # Eagerly streamed tool input that the SDK couldn't parse at all: re-issue.
                if attempt == 1:
                    raise ProviderError(
                        self.name, "unavailable", "Claude sent unreadable tool input"
                    ) from None
            except Exception as exc:  # noqa: BLE001
                raise map_error(exc) from exc
        return ToolTurn(
            content=[b.model_dump(mode="json", exclude_none=True) for b in final.content],
            stop_reason=final.stop_reason or "end_turn",
            model=final.model,
            input_tokens=final.usage.input_tokens,
            output_tokens=final.usage.output_tokens,
        )
