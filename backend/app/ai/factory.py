"""Builds provider clients from a user's own keys. Tests replace app.state.providers."""

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.gemini_provider import GeminiProvider
from app.ai.local_brain import LocalBrain
from app.ai.types import Provider, ProviderError

# Providers MIRA can chat with. Others (openai, elevenlabs) are used for voice.
CHAT_PROVIDERS = ("anthropic", "gemini")


class ProviderFactory:
    def __init__(self, local: LocalBrain | None = None) -> None:
        # The built-in brain (Ollama). Used when someone has no keys, or as a last fallback.
        self.local = local

    def local_ready(self) -> bool:
        return bool(self.local and self.local.ready)

    def chat(self, name: str, api_key: str) -> Provider:
        if name == "local" and self.local:
            return self.local.provider()
        if name == "anthropic":
            return AnthropicProvider(api_key)
        if name == "gemini":
            return GeminiProvider(api_key)
        raise ValueError(f"unknown chat provider {name}")

    async def verify(self, name: str, api_key: str) -> list[str] | None:
        """Return the model IDs the key can access."""
        if name in CHAT_PROVIDERS:
            return await self.chat(name, api_key).list_models()
        if name == "openai":
            from app.voice.openai_voice import list_openai_models

            return await list_openai_models(api_key)
        if name == "elevenlabs":
            from app.voice.elevenlabs_voice import verify_elevenlabs

            return await verify_elevenlabs(api_key)
        raise ProviderError(name, "bad_request", "unknown provider")
