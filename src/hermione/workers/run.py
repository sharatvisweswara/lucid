"""Backend worker entrypoint (console script: ``hermione-worker``).

Runs the procrastinate worker loop. This is a backend process, not a client
command — frontends never start it; the backend container or a local dev
session does.
"""

import asyncio

from hermione.config import settings
from hermione.logging import setup_logging
from hermione.workers import app


def main() -> None:
    """Open the procrastinate app and run the worker loop until interrupted."""
    setup_logging()

    async def _run() -> None:
        # Procrastinate requires the app to be opened (connection pool acquired)
        # before the worker loop can run.
        async with app.open_async():
            await app.run_worker_async(
                update_heartbeat_interval=settings.worker_heartbeat_seconds,
                stalled_worker_timeout=settings.worker_stale_seconds,
            )

    asyncio.run(_run())


if __name__ == "__main__":
    main()
