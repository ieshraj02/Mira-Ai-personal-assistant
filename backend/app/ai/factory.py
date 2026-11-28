"""Builds provider clients from a user's own keys. Tests replace app.state.providers."""

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.gemini_provider import GeminiProvider
from app.ai.types import Provider, ProviderError

# Providers MIRA can chat with. Others (openai, elevenlabs, picovoice) are used for voice/wake.
CHAT_PROVIDERS = ("anthropic", "gemini")


class ProviderFactory:
    def chat(self, name: str, api_key: str) -> Provider:
        if name == "anthropic":
            return AnthropicProvider(api_key)
        if name == "gemini":
            return GeminiProvider(api_key)
        raise ValueError(f"unknown chat provider {name}")

    async def verify(self, name: str, api_key: str) -> list[str] | None:
        """Return the model IDs the key can access, or None when the provider can't be
        verified from the server (Picovoice keys are checked on the device)."""
        if name in CHAT_PROVIDERS:
            return await self.chat(name, api_key).list_models()
        if name == "openai":
            from app.voice.openai_voice import list_openai_models

            return await list_openai_models(api_key)
        if name == "elevenlabs":
            from app.voice.elevenlabs_voice import verify_elevenlabs

            return await verify_elevenlabs(api_key)
        if name == "picovoice":
            return None
        raise ProviderError(name, "bad_request", "unknown provider")
