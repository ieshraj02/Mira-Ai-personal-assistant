"""Server-side sentence splitting (used by desktop/mobile clients that request TTS per sentence)."""

import re

_SENT = re.compile(r"[^.!?\n]+(?:[.!?]+|$)")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.findall(text) if s.strip()]
