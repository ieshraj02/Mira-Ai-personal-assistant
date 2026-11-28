"""ElevenLabs: key verification (REST via httpx; ElevenLabs is optional)."""

import httpx

from app.ai.types import ProviderError

BASE = "https://api.elevenlabs.io/v1"


async def verify_elevenlabs(api_key: str) -> list[str]:
    """Return the voice IDs available to this key."""
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(f"{BASE}/voices", headers={"xi-api-key": api_key})
    except httpx.HTTPError as exc:
        raise ProviderError("elevenlabs", "unavailable", "Could not reach ElevenLabs") from exc
    if r.status_code in (401, 403):
        raise ProviderError("elevenlabs", "auth", "API key rejected by ElevenLabs")
    if r.status_code >= 400:
        raise ProviderError("elevenlabs", "unavailable", f"ElevenLabs error {r.status_code}")
    return [v["voice_id"] for v in r.json().get("voices", [])]
