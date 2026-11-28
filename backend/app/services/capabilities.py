"""What MIRA can do for a user given the keys they've configured.

Claude is optional: with only a Gemini key, MIRA still chats, searches the web, summarises
and translates; deeper reasoning, research synthesis and computer tasks are switched off.
"""

from app.schemas.settings import Capability


def compute(keys: set[str]) -> list[Capability]:
    claude, gemini = "anthropic" in keys, "gemini" in keys
    openai, eleven, pico = "openai" in keys, "elevenlabs" in keys, "picovoice" in keys

    def cap(id_: str, label: str, ok: bool, why: str) -> Capability:
        return Capability(id=id_, label=label, available=ok, reason=None if ok else why)

    return [
        cap("chat", "Conversation", claude or gemini, "Add a Gemini or Claude API key."),
        cap(
            "web_search",
            "Live web answers with sources",
            gemini,
            "Needs a Gemini key (Google Search grounding).",
        ),
        cap(
            "deep_reasoning",
            "Complex reasoning, coding and planning",
            claude,
            "Needs a Claude key. Without it, Gemini answers these too, with less depth.",
        ),
        cap(
            "research",
            "Research reports (Gemini gathers, Claude analyses)",
            claude and gemini,
            "Needs both a Gemini and a Claude key.",
        ),
        cap(
            "tasks",
            "Computer and productivity tasks",
            claude,
            "Task planning and tool use need a Claude key.",
        ),
        cap(
            "memory",
            "Long-term memory search",
            gemini or openai,
            "Memory search needs embeddings from a Gemini or OpenAI key.",
        ),
        cap(
            "cloud_voice",
            "Cloud voices and speech recognition",
            openai or gemini or eleven,
            "Add an OpenAI, Gemini or ElevenLabs key. Device voices still work without one.",
        ),
        cap(
            "wake_word",
            "Wake word (hands-free)",
            pico,
            "Needs a Picovoice access key.",
        ),
    ]
