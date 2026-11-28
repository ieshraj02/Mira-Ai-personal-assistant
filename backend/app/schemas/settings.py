import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Gender = Literal["feminine", "masculine", "neutral"]


class Persona(BaseModel):
    """Adjustable personality. 0 = minimum, 10 = maximum."""

    model_config = ConfigDict(extra="forbid")

    humour: int = Field(6, ge=0, le=10)
    formality: int = Field(4, ge=0, le=10)
    friendliness: int = Field(7, ge=0, le=10)
    assertiveness: int = Field(6, ge=0, le=10)
    sarcasm: int = Field(3, ge=0, le=10)
    response_length: Literal["brief", "balanced", "detailed"] = "balanced"
    # Free-text style note from the user, e.g. "British spelling, no emoji".
    style_notes: str = Field("", max_length=400)
    gender: Gender = "feminine"


class VoicePrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # "auto": the free local voice (Piper) when the server has it, else the device's voices.
    # "browser" uses voices installed on the device; others need keys or a voice pack.
    provider: Literal["auto", "browser", "local", "openai", "gemini", "elevenlabs", "pack"] = "auto"
    voice_id: str | None = Field(None, max_length=200)
    # Speech recognition: "auto" prefers the free local recogniser (faster-whisper) on the
    # server, then the browser's engine, then a cloud key.
    stt_provider: Literal["auto", "browser", "local", "openai", "gemini"] = "auto"
    speed: float = Field(1.0, ge=0.5, le=2.0)
    style: str | None = Field(None, max_length=40)
    gender: Gender = "feminine"
    input_device: str | None = Field(None, max_length=200)
    output_device: str | None = Field(None, max_length=200)
    auto_speak: bool = True


class WakePrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    # openWakeWord model: a built-in id (e.g. "hey_jarvis") or the id of an uploaded custom model.
    model: str = Field("hey_jarvis", max_length=40)
    # Detection score needed to wake (openWakeWord's default is 0.5). Lower = more sensitive.
    threshold: float = Field(0.5, ge=0.05, le=0.95)
    listen_timeout_s: int = Field(8, ge=2, le=60)


class ModelPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claude_model: str | None = Field(None, max_length=100)
    gemini_model: str | None = Field(None, max_length=100)


class PrivacyPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_enabled: bool = True
    # Ask before saving a new long-term memory instead of saving automatically.
    confirm_memories: bool = False
    # Tasks: ask before every action that changes something, not only file changes.
    confirm_all_actions: bool = False
    # Optional Obsidian vault: memories are also kept as editable Markdown notes.
    vault_enabled: bool = False
    vault_path: str | None = Field(None, max_length=500)


_NAME_RE = re.compile(r"^[\w][\w .'-]{0,38}[\w.]$|^\w$", re.UNICODE)


class SettingsOut(BaseModel):
    assistant_name: str
    routing_mode: Literal["auto", "claude", "gemini"]
    persona: Persona
    voice: VoicePrefs
    wake: WakePrefs
    models: ModelPrefs
    privacy: PrivacyPrefs
    updated_at: datetime | None = None


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assistant_name: str | None = None
    routing_mode: Literal["auto", "claude", "gemini"] | None = None
    persona: Persona | None = None
    voice: VoicePrefs | None = None
    wake: WakePrefs | None = None
    models: ModelPrefs | None = None
    privacy: PrivacyPrefs | None = None

    @field_validator("assistant_name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = " ".join(v.split())
        if not _NAME_RE.fullmatch(v):
            raise ValueError("1-40 characters: letters, digits, spaces, . ' -")
        return v


class KeyIn(BaseModel):
    api_key: str = Field(min_length=8, max_length=500)

    @field_validator("api_key")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if any(c.isspace() for c in v):
            raise ValueError("API keys don't contain spaces")
        return v


class KeyOut(BaseModel):
    provider: str
    configured: bool
    key_hint: str | None = None
    verified_at: datetime | None = None
    last_error: str | None = None
    available_models: list[str] = []
    verification: Literal["verified", "unverified", "failed", "not_applicable", "none"] = "none"


class Capability(BaseModel):
    id: str
    label: str
    available: bool
    reason: str | None = None
