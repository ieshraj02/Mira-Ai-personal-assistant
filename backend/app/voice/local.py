"""Free, offline voice on the MIRA server: Piper for speech, faster-whisper for listening.

Both are optional (`uv sync --extra local-voice`) and need no API key. They're tuned for low CPU:
- faster-whisper runs int8 on CPU with greedy decoding (beam 1), voice-activity filtering so
  silence isn't decoded, and a small thread count. The "small" model is ~0.5 GB of RAM.
- Piper voices are small ONNX models (medium quality ≈ 60 MB) and synthesise faster than
  real time on one core.
- Models load on first use and are unloaded after `local_voice_idle_minutes` of no use.
- One local job runs at a time, so a burst of requests can't pin every core.

Piper voices are files the admin puts in `<data_dir>/piper-voices/` (an `X.onnx` plus
`X.onnx.json`), for example with:
    uv run python -m piper.download_voices en_US-lessac-medium --data-dir data/piper-voices
Whisper downloads its model from Hugging Face on first use, or set
MIRA_LOCAL_STT_MODEL to a local folder for fully offline use.
"""

from __future__ import annotations

import asyncio
import io
import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from app.ai.types import ProviderError
from app.core.config import Settings
from app.voice.catalog import Voice
from app.voice.packs import Manifest, PiperEngine


def whisper_installed() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    return True


@dataclass
class PiperVoiceFile:
    id: str
    language: str | None
    quality: str | None
    directory: Path

    def manifest(self) -> Manifest:
        return Manifest(
            name=self.id,
            engine="piper",
            gender="unknown",
            language=self.language,
            description=None,
            license=None,
            real_person=False,
            model=f"{self.id}.onnx",
            config=f"{self.id}.onnx.json",
        )


class LocalVoice:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.piper = PiperEngine()
        self._whisper = None
        self._whisper_used = 0.0
        self._load_lock = threading.Lock()
        self._job = asyncio.Semaphore(1)

    # ---- availability --------------------------------------------------------------------

    @property
    def voices_dir(self) -> Path:
        return Path(self.settings.data_dir) / "piper-voices"

    def piper_voices(self) -> list[PiperVoiceFile]:
        if not self.voices_dir.is_dir():
            return []
        out = []
        for model in sorted(self.voices_dir.glob("*.onnx")):
            cfg = model.with_suffix(".onnx.json")
            if not cfg.exists():
                continue
            lang = quality = None
            try:
                data = json.loads(cfg.read_text(encoding="utf-8"))
                lang = (data.get("language") or {}).get("code")
                quality = (data.get("audio") or {}).get("quality")
            except (OSError, json.JSONDecodeError):
                pass
            out.append(PiperVoiceFile(model.stem, lang, quality, self.voices_dir))
        return out

    def status(self) -> dict:
        piper_ok = PiperEngine.available()
        voices = self.piper_voices() if piper_ok else []
        tts_reason = None
        if not piper_ok:
            tts_reason = "Piper isn't installed on the server (uv sync --extra local-voice)."
        elif not voices:
            tts_reason = f"No Piper voices in {self.voices_dir} yet."
        stt_ok = whisper_installed()
        return {
            "tts": {"available": piper_ok and bool(voices), "reason": tts_reason},
            "stt": {
                "available": stt_ok,
                "model": self.settings.local_stt_model,
                "reason": None
                if stt_ok
                else "faster-whisper isn't installed on the server (uv sync --extra local-voice).",
            },
        }

    def voice_list(self) -> list[dict]:
        return [
            Voice(
                id=v.id,
                label=v.id,
                provider="local",
                gender="unknown",  # Piper voice files don't record gender
                description=" · ".join(x for x in (v.language, v.quality) if x) or None,
            ).dict()
            for v in self.piper_voices()
        ]

    # ---- speech --------------------------------------------------------------------------

    async def synthesize(self, text: str, voice_id: str, speed: float) -> bytes:
        voice = next((v for v in self.piper_voices() if v.id == voice_id), None)
        if voice is None:
            raise ProviderError("local", "model_not_found", f"Piper voice {voice_id} not found")
        async with self._job:
            return await asyncio.to_thread(
                self.piper.synthesize, voice.directory, voice.manifest(), text, speed
            )

    # ---- listening -----------------------------------------------------------------------

    def _model(self):
        with self._load_lock:
            if self._whisper is None:
                from faster_whisper import WhisperModel

                self._whisper = WhisperModel(
                    self.settings.local_stt_model,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=self.settings.local_voice_threads,
                    download_root=str(Path(self.settings.data_dir) / "whisper"),
                )
            self._whisper_used = time.monotonic()
            return self._whisper

    def _transcribe_sync(self, data: bytes, language: str | None) -> str:
        model = self._model()
        segments, _info = model.transcribe(
            io.BytesIO(data),
            language=language,
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return " ".join(s.text.strip() for s in segments).strip()

    async def transcribe(self, data: bytes, language: str | None = None) -> str:
        if not whisper_installed():
            raise ProviderError(
                "local", "not_configured", "faster-whisper isn't installed on the server"
            )
        async with self._job:
            try:
                return await asyncio.to_thread(self._transcribe_sync, data, language)
            except ProviderError:
                raise
            except Exception as exc:  # noqa: BLE001 - decode/model errors
                raise ProviderError(
                    "local", "unavailable", f"local transcription failed: {exc}"
                ) from exc

    def unload_idle(self) -> bool:
        """Free whisper's memory after a quiet period. Called periodically."""
        idle = self.settings.local_voice_idle_minutes * 60
        if self._whisper is not None and idle > 0 and time.monotonic() - self._whisper_used > idle:
            with self._load_lock:
                self._whisper = None
            PiperEngine._cache.clear()
            return True
        return False
