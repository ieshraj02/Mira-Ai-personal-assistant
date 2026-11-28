"""Text-to-speech and speech-to-text across providers, using each user's own keys.

The voice layer is independent of the reasoning layer: any TTS/STT provider can be paired with
any chat provider.
"""

from __future__ import annotations

import io
import struct
import wave
from dataclasses import dataclass

import httpx
import openai
from google import genai
from google.genai import types

from app.ai.types import ProviderError
from app.voice.catalog import STYLE_PRESETS, pick_model
from app.voice.openai_voice import map_error as map_openai

MAX_TTS_CHARS = 4000

OPENAI_TTS_PREFERRED = ["gpt-4o-mini-tts", "tts-1-hd", "tts-1"]
OPENAI_STT_PREFERRED = ["gpt-4o-mini-transcribe", "gpt-4o-transcribe", "whisper-1"]
GEMINI_TTS_PREFERRED = [
    "gemini-3.8-flash-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
]


@dataclass
class Audio:
    data: bytes
    mime: str


def style_text(style: str | None) -> str | None:
    if not style:
        return None
    preset = STYLE_PRESETS.get(style)
    return preset[1] if preset else None


def pcm_to_wav(pcm: bytes, rate: int = 24000, channels: int = 1, width: int = 2) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def is_wav(data: bytes) -> bool:
    return data[:4] == b"RIFF" and data[8:12] == b"WAVE"


class OpenAIVoice:
    def __init__(self, api_key: str, available_models: list[str] | None = None) -> None:
        self.client = openai.AsyncOpenAI(api_key=api_key, max_retries=2, timeout=60)
        self.available = available_models or []

    def tts_model(self) -> str:
        return pick_model(self.available, OPENAI_TTS_PREFERRED) or OPENAI_TTS_PREFERRED[0]

    async def synthesize(
        self, text: str, voice: str, speed: float, style: str | None = None
    ) -> Audio:
        model = self.tts_model()
        kwargs: dict = {"model": model, "voice": voice, "input": text, "response_format": "mp3"}
        instructions = style_text(style)
        if instructions and model.startswith("gpt-"):
            kwargs["instructions"] = instructions
        if speed != 1.0:
            kwargs["speed"] = speed
        try:
            resp = await self.client.audio.speech.create(**kwargs)
            return Audio(resp.content, "audio/mpeg")
        except Exception as exc:  # noqa: BLE001
            raise map_openai(exc) from exc

    async def transcribe(self, data: bytes, filename: str, mime: str) -> str:
        model = pick_model(self.available, OPENAI_STT_PREFERRED) or OPENAI_STT_PREFERRED[0]
        try:
            r = await self.client.audio.transcriptions.create(
                model=model, file=(filename, data, mime)
            )
            return r.text
        except Exception as exc:  # noqa: BLE001
            raise map_openai(exc) from exc


class GeminiVoice:
    def __init__(
        self, api_key: str, available_models: list[str] | None = None, chat_model: str = ""
    ) -> None:
        self.client = genai.Client(api_key=api_key)
        self.available = available_models or []
        self.chat_model = chat_model

    def tts_model(self) -> str:
        return (
            pick_model(self.available, GEMINI_TTS_PREFERRED, contains=("flash", "tts"))
            or GEMINI_TTS_PREFERRED[0]
        )

    async def synthesize(
        self, text: str, voice: str, speed: float, style: str | None = None
    ) -> Audio:
        from app.ai.gemini_provider import map_error

        delivery = [s for s in (style_text(style), _speed_words(speed)) if s]
        part = types.Part(text=text)
        if delivery:
            part.speech_metadata = {"style": "; ".join(delivery)}  # type: ignore[assignment]
        try:
            resp = await self.client.aio.models.generate_content(
                model=self.tts_model(),
                contents=[types.Content(role="user", parts=[part])],
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(voice=voice)),
                ),
            )
            data = resp.candidates[0].content.parts[0].inline_data.data
        except ProviderError:
            raise
        except (AttributeError, IndexError, TypeError) as exc:
            raise ProviderError("gemini", "unavailable", "Gemini returned no audio") from exc
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc
        # Unary responses are WAV; older models return raw 24 kHz PCM.
        return Audio(data if is_wav(data) else pcm_to_wav(data), "audio/wav")

    async def transcribe(self, data: bytes, filename: str, mime: str) -> str:
        from app.ai.gemini_provider import map_error

        try:
            resp = await self.client.aio.models.generate_content(
                model=self.chat_model,
                contents=[
                    types.Content(
                        role="user",
                        parts=[
                            types.Part(
                                inline_data=types.Blob(data=data, mime_type=mime.split(";")[0])
                            ),
                            types.Part(
                                text="Transcribe this speech verbatim. Output only the transcript, "
                                "nothing else. If there is no speech, output nothing."
                            ),
                        ],
                    )
                ],
            )
            return (resp.text or "").strip()
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc


def _speed_words(speed: float) -> str | None:
    if speed <= 0.85:
        return "speaking slowly"
    if speed >= 1.2:
        return "speaking rapidly"
    return None


class ElevenLabsVoice:
    BASE = "https://api.elevenlabs.io/v1"

    def __init__(self, api_key: str) -> None:
        self.key = api_key

    async def voices(self) -> list[dict]:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(f"{self.BASE}/voices", headers={"xi-api-key": self.key})
        if r.status_code in (401, 403):
            raise ProviderError("elevenlabs", "auth", "API key rejected by ElevenLabs")
        r.raise_for_status()
        return r.json().get("voices", [])

    async def synthesize(
        self, text: str, voice: str, speed: float, style: str | None = None
    ) -> Audio:
        body: dict = {"text": text}
        if speed != 1.0:
            body["voice_settings"] = {"speed": max(0.7, min(1.2, speed))}
        try:
            async with httpx.AsyncClient(timeout=60) as c:
                r = await c.post(
                    f"{self.BASE}/text-to-speech/{voice}",
                    headers={"xi-api-key": self.key, "accept": "audio/mpeg"},
                    json=body,
                )
        except httpx.HTTPError as exc:
            raise ProviderError("elevenlabs", "unavailable", "Could not reach ElevenLabs") from exc
        if r.status_code in (401, 403):
            raise ProviderError("elevenlabs", "auth", "API key rejected by ElevenLabs")
        if r.status_code == 404:
            raise ProviderError("elevenlabs", "model_not_found", "Voice not found in your account")
        if r.status_code == 429:
            raise ProviderError(
                "elevenlabs", "rate_limit", "ElevenLabs quota or rate limit reached"
            )
        if r.status_code >= 400:
            raise ProviderError("elevenlabs", "unavailable", f"ElevenLabs error {r.status_code}")
        return Audio(r.content, "audio/mpeg")


def wav_duration_s(data: bytes) -> float:
    with wave.open(io.BytesIO(data)) as w:
        return w.getnframes() / float(w.getframerate())


def silence_wav(ms: int = 200) -> bytes:
    return pcm_to_wav(struct.pack("<h", 0) * int(24000 * ms / 1000))
