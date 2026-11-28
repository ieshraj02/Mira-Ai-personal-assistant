"""Provider-neutral types shared by every AI provider adapter."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal, Protocol

Role = Literal["user", "assistant"]

# Error kinds drive fallback: retryable kinds try another provider, others surface to the user.
ErrorKind = Literal[
    "not_configured",  # no API key stored for this user
    "auth",  # key rejected
    "rate_limit",
    "unavailable",  # 5xx, overload, network
    "timeout",
    "bad_request",
    "model_not_found",
    "refusal",  # model declined
    "billing",
]
RETRYABLE_KINDS: frozenset[str] = frozenset(
    {"rate_limit", "unavailable", "timeout", "auth", "not_configured", "billing", "model_not_found"}
)


class ProviderError(Exception):
    def __init__(self, provider: str, kind: ErrorKind, message: str) -> None:
        super().__init__(f"{provider}: {kind}: {message}")
        self.provider = provider
        self.kind = kind
        self.message = message

    @property
    def can_fallback(self) -> bool:
        return self.kind in RETRYABLE_KINDS


@dataclass
class ChatMessage:
    role: Role
    content: str


@dataclass
class Citation:
    url: str
    title: str | None = None


@dataclass
class GenerateRequest:
    model: str
    system: str
    messages: list[ChatMessage]
    max_tokens: int = 8000
    web_search: bool = False
    # "low" | "medium" | "high"; mapped per provider.
    effort: str = "medium"


@dataclass
class Completion:
    provider: str
    model: str
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    citations: list[Citation] = field(default_factory=list)
    search_queries: list[str] = field(default_factory=list)


@dataclass
class TextDelta:
    text: str


@dataclass
class Done:
    completion: Completion


StreamEvent = TextDelta | Done


class Provider(Protocol):
    name: str

    def stream(self, req: GenerateRequest) -> AsyncIterator[StreamEvent]:
        """Yield TextDelta events, then exactly one Done. Raise ProviderError on failure."""
        ...

    async def list_models(self) -> list[str]:
        """Model IDs available to this key. Used to verify the key and validate model choices."""
        ...


@dataclass
class ToolTurn:
    """A model response in a tool loop: content blocks as API-shaped dicts."""

    content: list[dict]
    stop_reason: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
