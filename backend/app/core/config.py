"""Application settings, loaded from environment variables (prefix MIRA_) or a .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MIRA_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    environment: Literal["development", "test", "production"] = "development"
    app_name: str = "MIRA"

    # Database. Must use the asyncpg driver: postgresql+asyncpg://user:pass@host:5432/db
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/mira"

    # Auth. jwt_secret must be a long random string; generate with
    #   python -c "import secrets; print(secrets.token_urlsafe(64))"
    jwt_secret: SecretStr = Field(default=SecretStr(""))
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    # Fernet key used to encrypt third-party credentials at rest (integrations table).
    # Generate with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # noqa: E501
    secret_encryption_key: SecretStr = Field(default=SecretStr(""))

    # Comma-separated list of allowed browser origins.
    cors_origins: str = "http://localhost:5173,tauri://localhost,http://tauri.localhost"

    # Address people open MIRA at (the web app; the API is under /api on the same origin).
    # OAuth redirect URIs are built from it: <public_url>/api/v1/integrations/<provider>/callback
    public_url: str = "http://localhost:5173"
    # Built web app (frontend/dist) to serve from this process. Empty: API only.
    web_dir: str = ""
    # How often due reminders are checked, in seconds.
    reminder_check_seconds: int = 15

    # Rate limiting for auth endpoints (per client IP).
    auth_rate_limit_per_minute: int = 10

    # Retention policies (days). 0 disables purging for that category.
    audit_retention_days: int = 365
    model_usage_retention_days: int = 365

    # Default model IDs. Users can pick others in the model manager from the list their own key
    # reports (provider model listing), so nothing here is assumed to exist for every key.
    # Checked against https://platform.claude.com/docs (Claude) and
    # https://ai.google.dev/gemini-api/docs/models (Gemini) on 2026-11-28.
    default_claude_model: str = "claude-opus-5-5"
    default_gemini_model: str = "gemini-3.5-flash"
    default_gemini_embedding_model: str = "gemini-embedding-001"
    default_openai_embedding_model: str = "text-embedding-3-small"

    # Where uploaded voice packs and wake-word files are stored.
    data_dir: str = "./data"
    # Folders users may point their Obsidian vault at (comma-separated). Empty: <data_dir>/vaults.
    vault_roots: str = ""
    # How often to check vaults for edits made in Obsidian. 0 disables the background check.
    vault_sync_seconds: int = 30
    # Free local voice (optional extra "local-voice"): faster-whisper model size or folder path.
    local_stt_model: str = "small"
    local_voice_threads: int = 2
    local_voice_idle_minutes: int = 15
    # Piper voice downloaded automatically on first run when no voices are installed.
    local_tts_voice: str = "en_US-lessac-medium"

    # Built-in brain for people with no API keys: a small model served by Ollama (free, local).
    # Empty URL turns it off. The model is pulled automatically on first run.
    local_llm_url: str = "http://localhost:11434"
    local_llm_model: str = "llama3.2:3b"
    # Download free local models (wake word, Piper voice, Whisper, the built-in brain) on start.
    auto_download: bool = True

    # Embedding dimension used by the memories.embedding column (fixed by migration 0001).
    embedding_dimensions: int = 1536

    @field_validator("database_url")
    @classmethod
    def _require_asyncpg(cls, v: str) -> str:
        if not v.startswith("postgresql+asyncpg://"):
            raise ValueError("MIRA_DATABASE_URL must start with postgresql+asyncpg://")
        return v

    @property
    def vault_root_list(self) -> list[Path]:
        roots = [r.strip() for r in self.vault_roots.split(",") if r.strip()]
        return [Path(r) for r in roots] or [Path(self.data_dir) / "vaults"]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def validate_secrets(self) -> None:
        """Fail fast at startup if required secrets are missing or weak."""
        problems = []
        if len(self.jwt_secret.get_secret_value()) < 32:
            problems.append("MIRA_JWT_SECRET must be set to at least 32 characters")
        if not self.secret_encryption_key.get_secret_value():
            problems.append("MIRA_SECRET_ENCRYPTION_KEY must be set to a Fernet key")
        if problems:
            raise RuntimeError("Invalid configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
