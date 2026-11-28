"""Maintenance commands.

python -m app.cli purge     Apply retention policies (expired memories, tokens, old logs).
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


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] != "purge":
        print(__doc__)
        sys.exit(2)
    asyncio.run(_purge())


if __name__ == "__main__":
    main()
