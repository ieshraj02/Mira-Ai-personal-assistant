"""Voice: provider voice lists, TTS, STT, custom voice packs and wake-word files."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.ai.types import ProviderError
from app.api.deps import PrincipalDep, SessionDep
from app.core.crypto import SecretBox
from app.models import ApiKey, VoicePack, WakeWord
from app.services import audit
from app.services import keys as key_service
from app.voice import catalog, wakeword
from app.voice.packs import Manifest, PackError, PiperEngine, import_pack
from app.voice.service import MAX_TTS_CHARS, ElevenLabsVoice, GeminiVoice, OpenAIVoice

router = APIRouter(tags=["voice"])

MAX_AUDIO_BYTES = 25 * 1024 * 1024


class VoiceFactory:
    """Creates voice engines from a user's keys. Tests replace app.state.voice."""

    def make(self, provider: str, key: str, available: list[str], chat_model: str):
        if provider == "openai":
            return OpenAIVoice(key, available)
        if provider == "gemini":
            return GeminiVoice(key, available, chat_model)
        if provider == "elevenlabs":
            return ElevenLabsVoice(key)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown voice provider.")

    piper = PiperEngine()


async def _key_row(session, user_id, provider) -> ApiKey | None:
    return await session.scalar(
        select(ApiKey).where(ApiKey.user_id == user_id, ApiKey.provider == provider)
    )


async def _engine(request: Request, session, user_id, provider: str):
    row = await _key_row(session, user_id, provider)
    if row is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"No {provider} key configured. Add one in Settings or choose another voice.",
        )
    key = SecretBox(request.app.state.settings).decrypt(row.encrypted_key)["api_key"]
    from app.services import settings as settings_service

    prefs = await settings_service.load(session, user_id)
    chat_model = prefs.models.gemini_model or request.app.state.settings.default_gemini_model
    return request.app.state.voice.make(provider, key, row.available_models or [], chat_model)


def _provider_error(exc: ProviderError) -> HTTPException:
    code = status.HTTP_400_BAD_REQUEST if exc.kind == "auth" else status.HTTP_502_BAD_GATEWAY
    return HTTPException(code, f"{exc.provider}: {exc.message}")


@router.get("/voice/voices")
async def list_voices(request: Request, principal: PrincipalDep, session: SessionDep):
    keys = await key_service.configured(session, principal.user.id)
    out: dict = {
        "styles": [{"id": k, "label": v[0]} for k, v in catalog.STYLE_PRESETS.items()],
        "providers": {},
    }
    if "openai" in keys:
        row = await _key_row(session, principal.user.id, "openai")
        engine = OpenAIVoice.__new__(OpenAIVoice)
        engine.available = row.available_models or []
        model = engine.tts_model()
        out["providers"]["openai"] = {
            "model": model,
            "voices": [v.dict() for v in catalog.openai_voices(model)],
            "note": "OpenAI doesn't label its voices by gender. OpenAI requires telling listeners "
            "the voice is AI-generated.",
        }
    else:
        out["providers"]["openai"] = {"voices": [], "unavailable": "Add an OpenAI key."}
    if "gemini" in keys:
        out["providers"]["gemini"] = {
            "voices": [v.dict() for v in catalog.gemini_voices()],
            "note": "Gemini describes each voice's style but doesn't label gender.",
        }
    else:
        out["providers"]["gemini"] = {"voices": [], "unavailable": "Add a Gemini key."}
    if "elevenlabs" in keys:
        try:
            eng = await _engine(request, session, principal.user.id, "elevenlabs")
            voices = await eng.voices()
            out["providers"]["elevenlabs"] = {
                "voices": [
                    catalog.Voice(
                        id=v["voice_id"],
                        label=v.get("name", v["voice_id"]),
                        provider="elevenlabs",
                        gender=_eleven_gender((v.get("labels") or {}).get("gender")),
                        description=(v.get("labels") or {}).get("description") or v.get("category"),
                    ).dict()
                    for v in voices
                ]
            }
        except ProviderError as exc:
            out["providers"]["elevenlabs"] = {"voices": [], "unavailable": exc.message}
    else:
        out["providers"]["elevenlabs"] = {"voices": [], "unavailable": "Add an ElevenLabs key."}
    local = request.app.state.local_voice
    local_status = local.status()
    out["providers"]["local"] = {
        "voices": local.voice_list() if local_status["tts"]["available"] else [],
        "unavailable": local_status["tts"]["reason"],
        "stt": local_status["stt"],
        "note": "Free and offline: runs on the MIRA server with Piper and faster-whisper. "
        "No API key needed.",
    }
    packs = await session.scalars(select(VoicePack).where(VoicePack.user_id == principal.user.id))
    out["providers"]["pack"] = {
        "voices": [
            catalog.Voice(
                id=str(p.id),
                label=p.name,
                provider="pack",
                gender=p.gender,
                description=f"Imported {p.engine} voice",
            ).dict()
            for p in packs
        ],
        "piper_available": PiperEngine.available(),
    }
    return out


def _eleven_gender(g: str | None) -> str:
    return {"female": "feminine", "male": "masculine", "neutral": "neutral"}.get(
        (g or "").lower(), "unknown"
    )


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TTS_CHARS)
    provider: Literal["local", "openai", "gemini", "elevenlabs", "pack"]
    voice_id: str | None = Field(None, max_length=200)
    speed: float = Field(1.0, ge=0.5, le=2.0)
    style: str | None = Field(None, max_length=40)


@router.post("/voice/tts")
async def tts(body: TtsIn, request: Request, principal: PrincipalDep, session: SessionDep):
    if not body.voice_id and body.provider != "local":  # local uses its default voice
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a voice first.")
    try:
        if body.provider == "pack":
            audio_data, mime = await _pack_tts(request, session, principal.user.id, body)
        elif body.provider == "local":
            local = request.app.state.local_voice
            reason = local.status()["tts"]["reason"]
            if reason:
                raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, reason)
            audio_data = await local.synthesize(body.text, body.voice_id, body.speed)
            mime = "audio/wav"
        else:
            engine = await _engine(request, session, principal.user.id, body.provider)
            audio = await engine.synthesize(body.text, body.voice_id, body.speed, body.style)
            audio_data, mime = audio.data, audio.mime
    except ProviderError as exc:
        raise _provider_error(exc) from exc
    return Response(audio_data, media_type=mime, headers={"Cache-Control": "no-store"})


async def _pack_tts(request, session, user_id, body: TtsIn) -> tuple[bytes, str]:
    try:
        pack_id = uuid.UUID(body.voice_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Voice pack not found.") from exc
    pack = await session.scalar(
        select(VoicePack).where(VoicePack.id == pack_id, VoicePack.user_id == user_id)
    )
    if pack is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Voice pack not found.")
    man = Manifest(**pack.manifest)
    if pack.engine == "piper":
        factory = request.app.state.voice
        if not factory.piper.available():
            raise HTTPException(
                status.HTTP_501_NOT_IMPLEMENTED,
                "This server can't run local voices yet: install the 'voicepacks' extra "
                "(uv sync --extra voicepacks).",
            )
        import asyncio

        data = await asyncio.to_thread(
            factory.piper.synthesize, Path(pack.storage_path), man, body.text, body.speed
        )
        return data, "audio/wav"
    provider = "elevenlabs" if pack.engine == "elevenlabs" else "openai"
    engine = await _engine(request, session, user_id, provider)
    audio = await engine.synthesize(body.text, man.voice_id, body.speed, body.style)
    return audio.data, audio.mime


@router.post("/voice/stt")
async def stt(
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
    audio: UploadFile = File(...),
    provider: Literal["local", "openai", "gemini"] = Form(...),
    language: str | None = Form(None, max_length=8, pattern=r"^[a-z]{2,3}$"),
):
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Audio clip too long.")
    if not data:
        return {"text": ""}
    if provider == "local":
        local = request.app.state.local_voice
        reason = local.status()["stt"]["reason"]
        if reason:
            raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, reason)
        try:
            return {"text": await local.transcribe(data, language)}
        except ProviderError as exc:
            raise _provider_error(exc) from exc
    engine = await _engine(request, session, principal.user.id, provider)
    mime = audio.content_type or "audio/webm"
    ext = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg", "audio/wav": "wav"}.get(
        mime.split(";")[0], "webm"
    )
    try:
        text = await engine.transcribe(data, f"speech.{ext}", mime)
    except ProviderError as exc:
        raise _provider_error(exc) from exc
    return {"text": text}


# ---- voice packs ----------------------------------------------------------------------------


def _packs_root(request: Request, user_id: uuid.UUID) -> Path:
    root = Path(request.app.state.settings.data_dir) / "voicepacks" / str(user_id)
    root.mkdir(parents=True, exist_ok=True)
    return root


@router.get("/voice/packs")
async def list_packs(principal: PrincipalDep, session: SessionDep):
    rows = await session.scalars(
        select(VoicePack)
        .where(VoicePack.user_id == principal.user.id)
        .order_by(VoicePack.created_at)
    )
    return [
        {
            "id": str(p.id),
            "name": p.name,
            "engine": p.engine,
            "gender": p.gender,
            "size_bytes": p.size_bytes,
            "real_person": bool(p.consent),
            "license": p.manifest.get("license"),
            "created_at": p.created_at.isoformat(),
        }
        for p in rows
    ]


@router.post("/voice/packs", status_code=status.HTTP_201_CREATED)
async def upload_pack(
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
    file: UploadFile = File(...),
    consent_confirmed: bool = Form(False),
    consent_speaker: str | None = Form(None, max_length=100),
):
    data = await file.read(200 * 1024 * 1024 + 1)
    root = _packs_root(request, principal.user.id)
    try:
        pack_id, man, directory, size = import_pack(data, root)
    except PackError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    consent = None
    if man.real_person:
        if not consent_confirmed or not (consent_speaker or "").strip():
            shutil.rmtree(directory, ignore_errors=True)
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "This voice imitates a real person. Confirm you have their explicit permission "
                "and give their name to import it.",
            )
        consent = {
            "speaker": consent_speaker.strip(),  # type: ignore[union-attr]
            "attested_by_user": str(principal.user.id),
            "statement": "I have the explicit, informed permission of this person to use a "
            "synthetic copy of their voice in MIRA.",
        }
    pack = VoicePack(
        id=pack_id,
        user_id=principal.user.id,
        name=man.name,
        engine=man.engine,
        gender=man.gender,
        manifest=man.public(),
        storage_path=str(directory) if man.engine == "piper" else None,
        size_bytes=size,
        consent=consent,
    )
    if man.engine != "piper":
        shutil.rmtree(directory, ignore_errors=True)
    session.add(pack)
    audit.record(
        session,
        "voice.pack_imported",
        f"Voice pack '{man.name}' ({man.engine}) imported"
        + (f"; real-person voice, consent attested for {consent['speaker']}" if consent else ""),
        principal.user.id,
        principal.device_id,
    )
    await session.commit()
    return {"id": str(pack_id), "name": man.name, "engine": man.engine, "gender": man.gender}


@router.delete("/voice/packs/{pack_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_pack(pack_id: uuid.UUID, principal: PrincipalDep, session: SessionDep):
    pack = await session.scalar(
        select(VoicePack).where(VoicePack.id == pack_id, VoicePack.user_id == principal.user.id)
    )
    if pack is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Voice pack not found.")
    if pack.storage_path:
        shutil.rmtree(pack.storage_path, ignore_errors=True)
    await session.delete(pack)
    audit.record(
        session, "voice.pack_deleted", f"Voice pack '{pack.name}' deleted", principal.user.id
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- wake word (openWakeWord) --------------------------------------------------------------


@router.get("/wake/models")
async def wake_models(request: Request, principal: PrincipalDep, session: SessionDep):
    settings = request.app.state.settings
    rows = await session.scalars(
        select(WakeWord).where(WakeWord.user_id == principal.user.id).order_by(WakeWord.created_at)
    )
    return {
        "engine": "openwakeword",
        "runtime_ready": wakeword.runtime_ready(settings),
        "builtin": [
            {
                "id": mid,
                "phrase": phrase,
                "available": wakeword.builtin_file(settings, mid) is not None,
            }
            for mid, (phrase, _) in wakeword.BUILTIN.items()
        ],
        "custom": [
            {"id": str(w.id), "phrase": w.phrase, "created_at": w.created_at.isoformat()}
            for w in rows
        ],
        "license_note": wakeword.LICENSE_NOTE,
    }


_CACHE = {"Cache-Control": "private, max-age=86400"}


@router.get("/wake/runtime/{name}.onnx")
async def wake_runtime(
    name: Literal["melspectrogram", "embedding_model"], request: Request, _: PrincipalDep
):
    path = wakeword.runtime_file(request.app.state.settings, name)
    if not path.is_file():
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Wake-word models aren't installed on the server "
            "(python -m app.cli fetch-wake-models).",
        )
    return Response(path.read_bytes(), media_type="application/octet-stream", headers=_CACHE)


@router.get("/wake/models/{model_id}/file")
async def wake_model_file(
    model_id: str, request: Request, principal: PrincipalDep, session: SessionDep
):
    path = wakeword.builtin_file(request.app.state.settings, model_id)
    if path is not None:
        return Response(path.read_bytes(), media_type="application/octet-stream", headers=_CACHE)
    row = await _custom_wake(session, principal.user.id, model_id)
    return Response(row.data, media_type="application/octet-stream", headers=_CACHE)


async def _custom_wake(session, user_id: uuid.UUID, model_id: str) -> WakeWord:
    try:
        wid = uuid.UUID(model_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Wake-word model not found.") from exc
    row = await session.scalar(
        select(WakeWord).where(WakeWord.id == wid, WakeWord.user_id == user_id)
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Wake-word model not found.")
    return row


@router.post("/wake/models", status_code=status.HTTP_201_CREATED)
async def upload_wake_model(
    principal: PrincipalDep,
    session: SessionDep,
    file: UploadFile = File(...),
    phrase: str = Form(..., min_length=2, max_length=60),
):
    data = await file.read(wakeword.MAX_MODEL_BYTES + 1)
    if not (file.filename or "").lower().endswith(".onnx") or not wakeword.looks_like_onnx(data):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Upload an openWakeWord model in .onnx format (up to 5 MB).",
        )
    phrase = " ".join(phrase.split())
    row = await session.scalar(
        select(WakeWord).where(WakeWord.user_id == principal.user.id, WakeWord.phrase == phrase)
    )
    if row is None:
        row = WakeWord(user_id=principal.user.id, phrase=phrase, data=data)
        session.add(row)
    else:
        row.data = data
    audit.record(session, "wake.model_saved", f"Custom wake phrase '{phrase}'", principal.user.id)
    await session.commit()
    return {"id": str(row.id), "phrase": phrase}


@router.delete("/wake/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_wake_model(model_id: str, principal: PrincipalDep, session: SessionDep):
    row = await _custom_wake(session, principal.user.id, model_id)
    await session.delete(row)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
