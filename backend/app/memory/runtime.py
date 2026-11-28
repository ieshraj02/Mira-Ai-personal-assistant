"""Glue between the memory service and the rest of the app: which embedder and extractor a
user gets (from their own keys), and the hooks the orchestrator calls around each turn."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import SecretBox
from app.memory import service, vault
from app.memory.embeddings import Embedder, GeminiEmbedder, OpenAIEmbedder
from app.models import UserSettings
from app.services import keys as key_service
from app.services import settings as settings_service

log = logging.getLogger("mira.memory")


class EmbedderFactory:
    def make(self, provider: str, api_key: str, model: str) -> Embedder:
        if provider == "gemini":
            return GeminiEmbedder(api_key, model)
        return OpenAIEmbedder(api_key, model)


class MemoryRuntime:
    def __init__(self, settings: Settings, chat_factory: Callable[[], object]) -> None:
        self.settings = settings
        self.box = SecretBox(settings)
        self.embedders = EmbedderFactory()
        self._chat_factory = chat_factory  # late-bound so tests can swap the provider factory
        # Set at startup. Extraction then runs after the reply, on its own session, so it never
        # delays the end of a turn.
        self.sessionmaker = None
        self._tasks: set[asyncio.Task] = set()
        self._vault_locks: dict[uuid.UUID, asyncio.Lock] = {}
        self._fingerprints: dict[uuid.UUID, tuple] = {}
        self.vault_status: dict[uuid.UUID, dict] = {}
        self._poller: asyncio.Task | None = None

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """Wait for background extraction (used at shutdown and in tests)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def embedder_for(self, session: AsyncSession, user_id: uuid.UUID) -> Embedder | None:
        """Gemini embeddings if the user has a Gemini key, else OpenAI, else none (keyword
        search only). Claude has no embeddings API."""
        for provider, model in (
            ("gemini", self.settings.default_gemini_embedding_model),
            ("openai", self.settings.default_openai_embedding_model),
        ):
            key = await key_service.get_secret(session, self.box, user_id, provider)
            if key:
                return self.embedders.make(provider, key, model)
        return None

    async def _extractor(self, session: AsyncSession, user_id: uuid.UUID):
        """A cheap model call that picks out durable facts. Gemini (light model) preferred."""
        prefs = await settings_service.load(session, user_id)
        for provider in ("gemini", "anthropic"):
            key = await key_service.get_secret(session, self.box, user_id, provider)
            if not key:
                continue
            client = self._chat_factory().chat(provider, key)  # type: ignore[attr-defined]
            model = (
                prefs.models.gemini_model or self.settings.default_gemini_model
                if provider == "gemini"
                else prefs.models.claude_model or self.settings.default_claude_model
            )

            async def run(user_text: str, reply: str, client=client, model=model):
                return await service.extract_with_model(client, model, user_text, reply)

            return run
        return None

    async def recall_hook(self, session: AsyncSession, user_id: uuid.UUID, text: str) -> list[str]:
        embedder = await self.embedder_for(session, user_id)
        return [m.content for m in await service.recall(session, embedder, user_id, text)]

    async def after_turn(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        message_id: uuid.UUID,
        text: str,
        reply: str,
    ) -> None:
        if self.sessionmaker is None:
            await self._remember(session, user_id, message_id, text, reply)
            return

        async def job() -> None:
            try:
                async with self.sessionmaker() as s:
                    await self._remember(s, user_id, message_id, text, reply)
            except Exception:  # noqa: BLE001 - never surface; chat already finished
                log.exception("memory extraction failed")

        self._spawn(job())

    async def _remember(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        message_id: uuid.UUID,
        text: str,
        reply: str,
    ) -> None:
        prefs = await settings_service.load(session, user_id)
        if not prefs.privacy.memory_enabled:
            return
        await service.remember_from_turn(
            session,
            await self.embedder_for(session, user_id),
            await self._extractor(session, user_id),
            user_id,
            message_id,
            text,
            reply,
            confirm_first=prefs.privacy.confirm_memories,
        )
        if prefs.privacy.vault_enabled:
            self.notify(user_id)

    # ---- Obsidian vault -------------------------------------------------------------------

    def vault_dir(self, path: str | None, user_id: uuid.UUID) -> Path:
        return vault.resolve_vault(path, self.settings.vault_root_list, user_id)

    def notify(self, user_id: uuid.UUID) -> None:
        """Memories changed in MIRA: push them to the user's vault soon (if they use one)."""
        if self.sessionmaker is not None:
            self._spawn(self.sync_vault(user_id, quiet=True))

    async def sync_vault(self, user_id: uuid.UUID, quiet: bool = False) -> vault.SyncResult | None:
        lock = self._vault_locks.setdefault(user_id, asyncio.Lock())
        async with lock, self.sessionmaker() as session:
            prefs = await settings_service.load(session, user_id)
            if not prefs.privacy.vault_enabled:
                return None
            try:
                directory = self.vault_dir(prefs.privacy.vault_path, user_id)
                result = await vault.sync(
                    session, await self.embedder_for(session, user_id), user_id, directory
                )
            except (vault.VaultError, OSError) as exc:
                self.vault_status[user_id] = {"ok": False, "error": str(exc)}
                if quiet:
                    log.warning("vault sync failed for %s: %s", user_id, exc)
                    return None
                raise
            self._fingerprints[user_id] = (
                vault.fingerprint(directory),
                await vault.db_fingerprint(session, user_id),
            )
            self.vault_status[user_id] = {
                "ok": True,
                "path": str(directory),
                "last": result.__dict__,
            }
            return result

    async def poll_vaults_once(self) -> None:
        """Sync only the vaults whose files or memories changed since their last sync."""
        async with self.sessionmaker() as session:
            rows = await session.scalars(
                select(UserSettings).where(
                    UserSettings.privacy["vault_enabled"].as_boolean().is_(True)
                )
            )
            users = [(r.user_id, (r.privacy or {}).get("vault_path")) for r in rows]
            for user_id, path in users:
                try:
                    directory = self.vault_dir(path, user_id)
                    fp = (
                        await asyncio.to_thread(vault.fingerprint, directory),
                        await vault.db_fingerprint(session, user_id),
                    )
                except (vault.VaultError, OSError):
                    continue
                if self._fingerprints.get(user_id) != fp:
                    await self.sync_vault(user_id, quiet=True)

    def start_polling(self) -> None:
        seconds = self.settings.vault_sync_seconds
        if seconds <= 0 or self._poller is not None:
            return

        async def loop() -> None:
            while True:
                await asyncio.sleep(seconds)
                try:
                    await self.poll_vaults_once()
                except Exception:  # noqa: BLE001
                    log.exception("vault poll failed")

        self._poller = asyncio.create_task(loop())

    async def stop(self) -> None:
        if self._poller:
            self._poller.cancel()
            self._poller = None
        await self.drain()
