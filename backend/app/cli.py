"""Maintenance commands.

python -m app.cli purge              Apply retention policies (expired memories, tokens, logs).
python -m app.cli fetch-wake-models  Download openWakeWord's feature models and pre-trained
                                     wake words (free; pre-trained models are non-commercial).
"""

import asyncio
import sys

from app.core.config import get_settings
from app.db.session import make_engine, make_sessionmaker
from app.services.retention import purge_expired


async def _purge() -> None:
    settings = get_settings()
    engine = make_engine(settings)
    try:
        async with make_sessionmaker(engine)() as session:
            result = await purge_expired(session, settings)
        print(f"Purged: {result}")
    finally:
        await engine.dispose()


def _fetch_wake_models() -> None:
    from app.voice import wakeword

    settings = get_settings()
    fetched = wakeword.fetch(settings)
    print(f"Fetched {len(fetched)} file(s) into {wakeword.models_dir(settings)}")
    print(wakeword.LICENSE_NOTE)


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) == 2 else None
    if cmd == "purge":
        asyncio.run(_purge())
    elif cmd == "fetch-wake-models":
        _fetch_wake_models()
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
