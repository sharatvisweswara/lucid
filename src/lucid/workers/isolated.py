"""Native workers that recover only deliveries in their own queues."""

from procrastinate.manager import JobManager


class IsolatedJobManager(JobManager):
    async def prune_stalled_workers(self, seconds_since_heartbeat):
        # The library's global pruner would touch unrelated workers.
        return []
