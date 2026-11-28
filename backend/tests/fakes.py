"""Scripted stand-ins for provider SDKs. Used only by automated tests; never by the app."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.ai.types import Citation, Completion, Done, GenerateRequest, ProviderError, TextDelta


@dataclass
class Script:
    text: str = "Hello there."
    error: str | None = None  # ProviderError kind to raise
    error_after_chars: int = 0  # emit this many chars before failing
    citations: list[Citation] = field(default_factory=list)


class FakeProvider:
    def __init__(self, name: str, factory: FakeFactory) -> None:
        self.name = name
        self.factory = factory

    async def list_models(self) -> list[str]:
        return self.factory.models.get(self.name, [])

    async def stream(self, req: GenerateRequest):
        self.factory.calls.append((self.name, req))
        script = (self.factory.script_for and self.factory.script_for(self.name, req)) or (
            self.factory.scripts.get(self.name, Script())
        )
        if script.error and script.error_after_chars == 0:
            raise ProviderError(self.name, script.error, f"{script.error} (scripted)")
        sent = ""
        for word in script.text.split(" "):
            piece = (" " if sent else "") + word
            sent += piece
            yield TextDelta(piece)
            if script.error and len(sent) >= script.error_after_chars:
                raise ProviderError(self.name, script.error, f"{script.error} (scripted)")
        yield Done(
            Completion(
                provider=self.name,
                model=req.model,
                text=script.text,
                input_tokens=100,
                output_tokens=len(script.text.split()),
                citations=script.citations,
            )
        )


class FakeFactory:
    def __init__(self) -> None:
        self.scripts: dict[str, Script] = {}
        # Optional per-request override, e.g. to answer memory-extraction calls differently.
        self.script_for = None
        self.calls: list[tuple[str, GenerateRequest]] = []
        self.models = {
            "anthropic": ["claude-opus-5-5", "claude-sonnet-5-5"],
            "gemini": ["gemini-3.5-flash"],
            "openai": ["gpt-voice"],
        }
        self.reject_keys: set[str] = set()
        self.unreachable: set[str] = set()

    def chat(self, name: str, api_key: str) -> FakeProvider:
        return FakeProvider(name, self)

    async def verify(self, name: str, api_key: str):
        if api_key in self.reject_keys:
            raise ProviderError(name, "auth", "API key rejected")
        if name in self.unreachable:
            raise ProviderError(name, "unavailable", "could not reach provider")
        if name == "picovoice":
            return None
        return self.models.get(name, [])
