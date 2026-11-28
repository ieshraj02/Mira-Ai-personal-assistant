"""Custom voice packs: a small, documented zip format that users can import.

    my-voice.zip
      manifest.json
      <engine files>

manifest.json (format "mira-voice-pack/1"):
    {
      "format": "mira-voice-pack/1",
      "name": "Aurora",
      "engine": "piper" | "elevenlabs" | "openai_custom",
      "gender": "feminine" | "masculine" | "neutral" | "unknown",
      "language": "en_US",
      "description": "optional",
      "license": "where the voice came from / its licence",
      // engine "piper": local neural TTS on the MIRA server (uv sync --extra voicepacks)
      "model": "voice.onnx", "config": "voice.onnx.json",
      // engine "elevenlabs" / "openai_custom": a custom voice that lives in the user's own
      // provider account (needs that provider's key in Settings)
      "voice_id": "…",
      // Required when the voice imitates a real person:
      "real_person": true | false
    }

Cloning a real person's voice requires the importer to confirm they have that person's
explicit consent; the confirmation is stored with the pack and written to the audit log.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

FORMAT = "mira-voice-pack/1"
ENGINES = ("piper", "elevenlabs", "openai_custom")
MAX_ZIP_BYTES = 200 * 1024 * 1024
MAX_UNCOMPRESSED = 400 * 1024 * 1024
ALLOWED_SUFFIXES = {".onnx", ".json", ".txt", ".md"}


class PackError(ValueError):
    pass


@dataclass
class Manifest:
    name: str
    engine: str
    gender: str
    language: str | None
    description: str | None
    license: str | None
    real_person: bool
    model: str | None = None
    config: str | None = None
    voice_id: str | None = None

    def public(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


def _str(m: dict, key: str, max_len: int, required: bool = False) -> str | None:
    v = m.get(key)
    if v is None:
        if required:
            raise PackError(f"manifest.{key} is required")
        return None
    if not isinstance(v, str) or not v.strip() or len(v) > max_len:
        raise PackError(f"manifest.{key} must be a string of at most {max_len} characters")
    return v.strip()


def parse_manifest(raw: bytes) -> Manifest:
    try:
        m = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise PackError("manifest.json is not valid JSON") from exc
    if not isinstance(m, dict) or m.get("format") != FORMAT:
        raise PackError(f'manifest.format must be "{FORMAT}"')
    engine = m.get("engine")
    if engine not in ENGINES:
        raise PackError(f"manifest.engine must be one of {', '.join(ENGINES)}")
    gender = m.get("gender", "unknown")
    if gender not in ("feminine", "masculine", "neutral", "unknown"):
        raise PackError("manifest.gender must be feminine, masculine, neutral or unknown")
    if not isinstance(m.get("real_person", False), bool):
        raise PackError("manifest.real_person must be true or false")
    man = Manifest(
        name=_str(m, "name", 60, required=True),  # type: ignore[arg-type]
        engine=engine,
        gender=gender,
        language=_str(m, "language", 20),
        description=_str(m, "description", 300),
        license=_str(m, "license", 500),
        real_person=bool(m.get("real_person", False)),
    )
    if engine == "piper":
        man.model = _str(m, "model", 200, required=True)
        man.config = _str(m, "config", 200, required=True)
    else:
        vid = _str(m, "voice_id", 200, required=True)
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", vid or ""):
            raise PackError("manifest.voice_id contains invalid characters")
        man.voice_id = vid
    return man


def _safe_name(name: str) -> str:
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or len(p.parts) != 1:
        raise PackError(f"unsafe or nested path in pack: {name}")
    return p.name


def import_pack(data: bytes, dest_root: Path) -> tuple[uuid.UUID, Manifest, Path, int]:
    """Validate and unpack. Returns (pack_id, manifest, directory, total_bytes)."""
    if len(data) > MAX_ZIP_BYTES:
        raise PackError("voice pack is larger than 200 MB")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise PackError("voice pack must be a .zip file") from exc
    with zf:
        names = {i.filename: i for i in zf.infolist() if not i.is_dir()}
        if "manifest.json" not in names:
            raise PackError("manifest.json missing at the top level of the zip")
        if sum(i.file_size for i in names.values()) > MAX_UNCOMPRESSED:
            raise PackError("voice pack expands to more than 400 MB")
        manifest = parse_manifest(zf.read("manifest.json"))
        needed = [n for n in (manifest.model, manifest.config) if n]
        for n in needed:
            _safe_name(n)
            if n not in names:
                raise PackError(f"{n} listed in manifest but missing from the zip")
        pack_id = uuid.uuid4()
        target = dest_root / str(pack_id)
        target.mkdir(parents=True, exist_ok=False)
        total = 0
        try:
            for name, info in names.items():
                safe = _safe_name(name)
                if Path(safe).suffix.lower() not in ALLOWED_SUFFIXES:
                    raise PackError(f"file type not allowed in voice pack: {safe}")
                with zf.open(info) as src, open(target / safe, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                total += info.file_size
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise
    return pack_id, manifest, target, total


class PiperEngine:
    """Local synthesis with Piper (optional dependency)."""

    _cache: dict[str, object] = {}

    @staticmethod
    def available() -> bool:
        try:
            import piper  # noqa: F401
        except ImportError:
            return False
        return True

    def synthesize(self, directory: Path, manifest: Manifest, text: str, speed: float) -> bytes:
        from piper import PiperVoice, SynthesisConfig  # type: ignore[attr-defined]

        key = str(directory)
        voice = self._cache.get(key)
        if voice is None:
            voice = PiperVoice.load(directory / manifest.model, directory / manifest.config)  # type: ignore[operator]
            self._cache[key] = voice
        buf = io.BytesIO()
        import wave

        with wave.open(buf, "wb") as w:
            voice.synthesize_wav(  # type: ignore[attr-defined]
                text, w, syn_config=SynthesisConfig(length_scale=1.0 / max(0.5, min(2.0, speed)))
            )
        return buf.getvalue()
