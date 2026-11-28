"""Voices each provider actually offers, as documented by the provider.

Only voices published by the provider are listed. Gender is shown only where the provider
labels it (ElevenLabs, voice packs); OpenAI and Gemini publish no gender for their voices, so
MIRA marks those "not labelled" instead of guessing.

Sources (checked 2026-11-28):
- OpenAI: https://developers.openai.com/api/docs/guides/text-to-speech
- Gemini: https://ai.google.dev/gemini-api/docs/generate-content/speech-generation
"""

from dataclasses import asdict, dataclass

OPENAI_VOICES = [
    "marin",
    "cedar",
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "fable",
    "nova",
    "onyx",
    "sage",
    "shimmer",
    "verse",
]
# tts-1 / tts-1-hd support only this subset.
OPENAI_LEGACY_VOICES = {"alloy", "ash", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer"}
OPENAI_RECOMMENDED = {"marin", "cedar"}

# Gemini prebuilt voices and the style the docs give for each.
GEMINI_VOICES = {
    "Zephyr": "Bright",
    "Puck": "Upbeat",
    "Charon": "Informative",
    "Kore": "Firm",
    "Fenrir": "Excitable",
    "Leda": "Youthful",
    "Orus": "Firm",
    "Aoede": "Breezy",
    "Callirrhoe": "Easy-going",
    "Autonoe": "Bright",
    "Enceladus": "Breathy",
    "Iapetus": "Clear",
    "Umbriel": "Easy-going",
    "Algieba": "Smooth",
    "Despina": "Smooth",
    "Erinome": "Clear",
    "Algenib": "Gravelly",
    "Rasalgethi": "Informative",
    "Laomedeia": "Upbeat",
    "Achernar": "Soft",
    "Alnilam": "Firm",
    "Schedar": "Even",
    "Gacrux": "Mature",
    "Pulcherrima": "Forward",
    "Achird": "Friendly",
    "Zubenelgenubi": "Casual",
    "Vindemiatrix": "Gentle",
    "Sadachbia": "Lively",
    "Sadaltager": "Knowledgeable",
    "Sulafat": "Warm",
}

# The spec's five voice styles. They are delivery instructions sent to providers that accept
# them (OpenAI gpt-4o-mini-tts `instructions`, Gemini `speech_metadata.style`), not new voices.
STYLE_PRESETS = {
    "warm_natural": ("Warm and Natural", "Speak warmly and naturally, like a friend."),
    "calm_professional": (
        "Calm and Professional",
        "Speak calmly and professionally, measured pace.",
    ),
    "bright_friendly": ("Bright and Friendly", "Speak brightly and in a friendly, upbeat way."),
    "soft_reassuring": ("Soft and Reassuring", "Speak softly and reassuringly, gentle pace."),
    "clear_energetic": ("Clear and Energetic", "Speak clearly with energy and crisp articulation."),
}


@dataclass
class Voice:
    id: str
    label: str
    provider: str
    gender: str  # feminine | masculine | neutral | unknown (= not labelled by provider)
    description: str | None = None
    styles: bool = False  # accepts style presets
    preview: bool = True

    def dict(self) -> dict:
        return asdict(self)


def openai_voices(tts_model: str | None) -> list[Voice]:
    legacy = tts_model is not None and tts_model.startswith("tts-1")
    out = []
    for v in OPENAI_VOICES:
        if legacy and v not in OPENAI_LEGACY_VOICES:
            continue
        out.append(
            Voice(
                id=v,
                label=v.capitalize(),
                provider="openai",
                gender="unknown",
                description="Recommended by OpenAI" if v in OPENAI_RECOMMENDED else None,
                styles=not legacy,
            )
        )
    return out


def gemini_voices() -> list[Voice]:
    return [
        Voice(
            id=name, label=name, provider="gemini", gender="unknown", description=style, styles=True
        )
        for name, style in GEMINI_VOICES.items()
    ]


def pick_model(
    available: list[str], preferred: list[str], contains: tuple[str, ...] = ()
) -> str | None:
    """Choose a model the user's key actually lists: first preferred match, else any containing
    all `contains` substrings."""
    s = set(available)
    for m in preferred:
        if m in s:
            return m
    if contains:
        for m in sorted(available, reverse=True):
            if all(c in m for c in contains):
                return m
    return None
