"""Keeps track of the built-in brain (Ollama) and downloads its model on first run."""

from __future__ import annotations

import asyncio
import json
import logging

import httpx

from app.ai.local_provider import OllamaProvider
from app.core.config import Settings

log = logging.getLogger("mira.local_brain")


class LocalBrain:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport
        self.enabled = bool(settings.local_llm_url)
        self.model = settings.local_llm_model
        self.ready = False
        self.reachable = False
        self.progress: float | None = None  # 0..1 while downloading
        self.error: str | None = None
        self._pulling = False

    def provider(self) -> OllamaProvider:
        return OllamaProvider(self.settings.local_llm_url, self.model, self.transport)

    def status(self) -> dict:
        if not self.enabled:
            reason = "The built-in model is turned off on this server (MIRA_LOCAL_LLM_URL)."
        elif self.ready:
            reason = None
        elif self.progress is not None:
            reason = f"Downloading the built-in model {self.model} ({self.progress:.0%})."
        elif not self.reachable:
            reason = (
                "Install Ollama (free, ollama.com) on the server so MIRA can answer without "
                "API keys. The Docker setup includes it."
            )
        else:
            reason = self.error or f"The built-in model {self.model} isn't downloaded yet."
        return {
            "available": self.ready,
            "model": self.model,
            "reason": reason,
            "progress": self.progress,
        }

    def _names_match(self, names: list[str]) -> bool:
        want = self.model if ":" in self.model else f"{self.model}:latest"
        return want in names

    async def refresh(self) -> bool:
        """Check Ollama and whether the model is there. Cheap; safe to call periodically."""
        if not self.enabled:
            return False
        try:
            names = await self.provider().list_models()
        except Exception:  # noqa: BLE001 - any failure just means "not reachable"
            self.reachable = self.ready = False
            return False
        self.reachable = True
        self.ready = self._names_match(names)
        return self.ready

    async def ensure_model(self) -> bool:
        """Pull the model if Ollama is running and doesn't have it yet."""
        if not self.enabled or self._pulling:
            return self.ready
        if await self.refresh() or not self.reachable:
            return self.ready
        self._pulling = True
        self.progress = 0.0
        self.error = None
        try:
            async with httpx.AsyncClient(
                base_url=self.settings.local_llm_url,
                transport=self.transport,
                timeout=httpx.Timeout(None, connect=5.0),
                trust_env=False,
            ) as c:
                async with c.stream(
                    "POST", "/api/pull", json={"model": self.model, "stream": True}
                ) as r:
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        data = json.loads(line)
                        if data.get("error"):
                            raise RuntimeError(data["error"])
                        total, done = data.get("total"), data.get("completed")
                        if total and done is not None:
                            self.progress = min(done / total, 1.0)
            log.info("Built-in model %s downloaded", self.model)
        except Exception as exc:  # noqa: BLE001 - reported in status, retried on next start
            self.error = f"Couldn't download {self.model}: {exc}"
            log.warning(self.error)
        finally:
            self._pulling = False
            self.progress = None
        return await self.refresh()

    async def watch(self, every_s: float = 30.0) -> None:
        """Background loop: notice Ollama starting later, and pull the model when it does."""
        while True:
            try:
                if self.settings.auto_download:
                    await self.ensure_model()
                else:
                    await self.refresh()
            except Exception:  # noqa: BLE001 - never let the loop die
                log.exception("local brain check failed")
            await asyncio.sleep(every_s)
