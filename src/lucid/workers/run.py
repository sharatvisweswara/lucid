"""Backend worker entrypoint for ordinary queues and mandatory input processing."""

import asyncio

from lucid.config import settings
from lucid.logging import setup_logging
from lucid.workers import app
from lucid.workers.understanding_recovery import recover_stalled

# Per-stream Plaid queues and the scheduled AI queues have their own workers.
ORDINARY_QUEUES = ["builtin", "default", "poll", "ingest", "understanding", "intelligence", "chat"]


async def run_with_recovery(queues):
    """Run the selected queues with crash recovery for the dedicated ingestion queue."""

    async def watch():
        while True:
            await recover_stalled()
            await asyncio.sleep(settings.worker_stale_seconds)

    async with app.open_async(), asyncio.TaskGroup() as group:
        recovery = group.create_task(watch())
        try:
            await app.run_worker_async(
                queues=queues,
                update_heartbeat_interval=settings.worker_heartbeat_seconds,
                stalled_worker_timeout=settings.worker_stale_seconds,
            )
        finally:
            recovery.cancel()


def main() -> None:
    setup_logging()
    asyncio.run(run_with_recovery(ORDINARY_QUEUES))


if __name__ == "__main__":
    main()
