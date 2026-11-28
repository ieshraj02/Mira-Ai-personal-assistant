"""OpenAI speech: key verification, text-to-speech and transcription (official openai SDK)."""

import openai

from app.ai.types import ProviderError


def map_error(exc: Exception) -> ProviderError:
    if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
        return ProviderError("openai", "auth", "API key rejected by OpenAI")
    if isinstance(exc, openai.RateLimitError):
        return ProviderError("openai", "rate_limit", "OpenAI rate limit or quota reached")
    if isinstance(exc, openai.APITimeoutError):
        return ProviderError("openai", "timeout", "OpenAI request timed out")
    if isinstance(exc, openai.APIConnectionError):
        return ProviderError("openai", "unavailable", "Could not reach OpenAI")
    if isinstance(exc, openai.NotFoundError):
        return ProviderError("openai", "model_not_found", "Model not available to this key")
    if isinstance(exc, openai.APIStatusError):
        kind = "unavailable" if exc.status_code >= 500 else "bad_request"
        return ProviderError("openai", kind, f"OpenAI error {exc.status_code}")
    return ProviderError("openai", "unavailable", type(exc).__name__)


async def list_openai_models(api_key: str) -> list[str]:
    client = openai.AsyncOpenAI(api_key=api_key, max_retries=1, timeout=20)
    try:
        return [m.id async for m in client.models.list()]
    except Exception as exc:  # noqa: BLE001
        raise map_error(exc) from exc
