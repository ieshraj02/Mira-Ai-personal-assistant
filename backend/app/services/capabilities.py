"""What MIRA can do for a user given the keys they've configured.

Claude is optional: with only a Gemini key, MIRA still chats, searches the web, summarises
and translates; deeper reasoning, research synthesis and computer tasks are switched off.
"""

from app.schemas.settings import Capability


def compute(
    keys: set[str],
    wake_ready: bool = False,
    local_voice: dict | None = None,
    connected: list[str] | None = None,
    local_brain: dict | None = None,
) -> list[Capability]:
    local_voice = local_voice or {}
    brain = local_brain or {}
    brain_ok = bool(brain.get("available"))
    local_tts = local_voice.get("tts", {})
    local_stt = local_voice.get("stt", {})
    claude, gemini = "anthropic" in keys, "gemini" in keys
    openai, eleven = "openai" in keys, "elevenlabs" in keys

    def cap(id_: str, label: str, ok: bool, why: str) -> Capability:
        return Capability(id=id_, label=label, available=ok, reason=None if ok else why)

    return [
        cap(
            "chat",
            "Conversation",
            claude or gemini or brain_ok,
            "Add a Gemini or Claude API key, or wait for the free built-in model to download."
            if brain.get("progress") is not None
            else "Add a Gemini or Claude API key, or install Ollama for the free built-in model.",
        ),
        cap(
            "local_brain",
            f"Free built-in model ({brain.get('model') or 'offline'}), basic answers only",
            brain_ok,
            brain.get("reason") or "Not set up on the server.",
        ),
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
            "reminders",
            "Reminders on all your devices",
            True,
            "",
        ),
        cap(
            "calendar_mail",
            "Calendar and email (Google or Microsoft)",
            claude and bool(connected),
            "Needs a Claude key and a connected Google or Microsoft account (Connected services)."
            if claude
            else "Needs a Claude key, then connect Google or Microsoft in Connected services.",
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
            "Add an OpenAI, Gemini or ElevenLabs key. Device voices and the free local voice "
            "still work without one.",
        ),
        cap(
            "local_speech",
            "Free offline voice (Piper)",
            bool(local_tts.get("available")),
            local_tts.get("reason") or "Not set up on the server.",
        ),
        cap(
            "local_listening",
            "Free offline speech recognition (faster-whisper)",
            bool(local_stt.get("available")),
            local_stt.get("reason") or "Not set up on the server.",
        ),
        cap(
            "wake_word",
            "Wake word (hands-free, free and on-device)",
            wake_ready,
            "The server admin needs to fetch the openWakeWord models once "
            "(python -m app.cli fetch-wake-models).",
        ),
    ]
