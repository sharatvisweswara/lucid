"""Bounded deterministic matching; no inference or source acquisition."""

import uuid

from procrastinate import RetryStrategy

from lucid.activity.recording import observe, outcome, processing, stage, worker_task
from lucid.associations.engine import generate
from lucid.associations.policies import apply_policies
from lucid.associations.queue import enqueue
from lucid.db import async_session
from lucid.workers import app


@worker_task(
    app, name="refresh_associations", queue="ingest", retry=RetryStrategy(max_attempts=3, wait=5)
)
@processing
async def refresh_associations(document_id: str):
    async with stage("relationships"), async_session() as session:
        result = await generate(session, uuid.UUID(document_id))
        if result["status"] == "continuation":
            await enqueue(session, uuid.UUID(document_id))
        await session.commit()
    async with stage("relationships"):
        confirmed = await apply_policies(uuid.UUID(document_id))
    observe("confirmed_connections", confirmed)
    observe("comparisons", result["comparisons"])
    observe("suggestions", result["created"])
    outcome(
        skipped=result["status"] in {"disabled", "missing"},
        message_key="connections_limited"
        if result["status"] == "pilot_limit"
        else "connections_complete",
    )
