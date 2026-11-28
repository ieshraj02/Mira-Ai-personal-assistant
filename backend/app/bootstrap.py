"""First-run downloads, so MIRA works by itself with no API keys and no manual setup.

Runs in the background after start-up: the server answers requests straight away, and each
feature turns on as its files arrive. Everything here is free and comes from the projects'
official release locations. Turn it off with MIRA_AUTO_DOWNLOAD=false.
"""

from __future__ import annotations

import asyncio
import logging

from app.core.config import Settings
from app.voice import wakeword
from app.voice.local import LocalVoice

log = logging.getLogger("mira.bootstrap")


async def first_run(settings: Settings, local_voice: LocalVoice) -> None:
    if not settings.auto_download:
        return
    try:
        if not wakeword.runtime_ready(settings):
            fetched = await asyncio.to_thread(wakeword.fetch, settings)
            log.info("Wake word models ready (%d file(s) fetched)", len(fetched))
    except Exception as exc:  # noqa: BLE001 - a missing feature, not a fatal error
        log.warning("Could not fetch wake word models: %s", exc)
    try:
        done = await asyncio.to_thread(local_voice.ensure_downloads)
        if done:
            log.info("Local voice ready: %s", ", ".join(done))
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not download local voice models: %s", exc)
