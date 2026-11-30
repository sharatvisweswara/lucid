"""Best-effort event writing and explicit application lifecycle evidence.

No exception string or arbitrary metadata is accepted by this module. Journal writes
use short independent transactions and have no FKs into source/ingest transactions.
"""

import asyncio
import re
import time
import uuid
from contextlib import asynccontextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field

from sqlalchemy import text

from lucid.config import settings
from lucid.db import async_session
from lucid.models.knowledge import ActivityEvent

STATUSES = {"queued", "running", "succeeded", "failed", "skipped", "interrupted", "cancelled"}
CATEGORIES = {"sync", "processing", "scheduled_ai"}
STAGES = {
    "queue": "Waiting for worker",
    "worker": "Worker started",
    "poll": "Polling source",
    "acquire": "Acquiring content",
    "normalize": "Normalizing content",
    "classify": "Classifying content",
    "extract": "Extracting structured information",
    "email_cleanup": "Cleaning email content",
    "chunk": "Creating chunks",
    "embed": "Embedding chunks",
    "summarize": "Summarizing content",
    "title": "Selecting document title",
    "entities": "Extracting entities",
    "relationships": "Finding relationships",
    "references": "Finding source references",
    "result": "Work outcome",
}
MESSAGES = {
    "queued": "Work is durably queued for a worker.",
    "running": "Work is in progress.",
    "succeeded": "This step completed.",
    "failed": "This step failed. Check source or model settings and retry.",
    "skipped": "Work was skipped because it is disabled, not due, or already in progress.",
    "interrupted": "Work stopped or its outcome is unknown. Check worker availability.",
}
RESULT_MESSAGES = {
    "succeeded": "Processing completed; the document is ready.",
    "failed": "Processing failed. Check source or model settings and retry.",
    "sync_succeeded": "Poll completed. Observed results are shown in the counts.",
    "sync_failed": "Poll encountered failures. Check source settings and retry.",
    "sync_empty": "Poll completed with no new content captured.",
    "unconfirmed": "Work returned without a confirmed outcome. Check source settings.",
    "not_modified": "Source has not changed since the previous poll.",
    "unavailable": "Source is missing, disabled, or not configured. Check source settings.",
    "duplicate": "A poll is already queued or running for this source.",
    "rate_limited": "Source asked Lucid to wait. Polling will resume after the retry delay.",
    "document_missing": "Document no longer exists; no content was processed.",
    "optional_skipped": "This optional step was not needed for this content.",
    "fallback": "Model output was unusable; fallback preserved. Check model settings.",
    "connections_complete": "Related-document check completed.",
    "connections_limited": "Related-document check reached the pilot limit. Review the coverage.",
    "awaiting_understanding": "Capture complete. Document understanding is queued.",
    "understanding_complete": "Document analysis completed.",
    "understanding_stale": (
        "A newer analysis or source superseded this result; it was not published."
    ),
    "understanding_partial": (
        "Document analysis finished with missing or failed steps. Review the results."
    ),
}
COUNT_KEYS = {
    "classes",
    "objects",
    "understanding_runs",
    "comparisons",
    "suggestions",
    "confirmed_connections",
    "discovered",
    "captured",
    "processed",
    "failed",
    "skipped",
    "unchanged",
    "metadata_updated",
    "chunks",
    "embeddings",
    "entities",
    "relationships",
    "references",
    "quarantined",
    "rejected",
    "new_metadata",
    "skipped_new",
    "rechecked",
    "reopened",
    "pending_retried",
    "indexed",
    "metadata_fetches",
    "body_fetches",
    "missing_locations",
    "metadata_backlog",
    "skipped_backlog",
    "pending_backlog",
    "item_errors",
    "step_failures",
}


def display(value: str | None) -> str | None:
    """Bound display labels and omit URLs (including query credentials) entirely."""
    if not value:
        return None
    value = re.sub(r"[a-z][a-z0-9+.-]*://\S+", "[link]", str(value), flags=re.I)
    value = re.sub(r"\?[^\s]+", "[query]", value)
    return " ".join(value.split())[:160] or None


async def record(
    *,
    run_id: str,
    category: str,
    status: str,
    stage: str,
    job_id: int | None = None,
    parent_run_id: str | None = None,
    stream_id=None,
    document_id=None,
    source_name=None,
    document_title=None,
    counts: dict | None = None,
    duration_ms: int | None = None,
    message_key: str | None = None,
) -> bool:
    """Telemetry must never change work's return value, exception, or transaction."""
    if category not in CATEGORIES or status not in STATUSES or stage not in STAGES:
        return False
    try:
        async with asyncio.timeout(0.75):
            async with async_session() as session:
                await session.execute(text("SET LOCAL lock_timeout = '150ms'"))
                await session.execute(text("SET LOCAL statement_timeout = '350ms'"))
                session.add(
                    ActivityEvent(
                        run_id=run_id,
                        parent_run_id=parent_run_id,
                        job_id=job_id,
                        category=category,
                        status=status,
                        stage=stage,
                        title=STAGES[stage],
                        message=RESULT_MESSAGES.get(message_key, MESSAGES[status]),
                        stream_id=str(stream_id) if stream_id else None,
                        document_id=str(document_id) if document_id else None,
                        source_name=display(source_name),
                        document_title=display(document_title),
                        counts={
                            k: v
                            for k, v in (counts or {}).items()
                            if k in COUNT_KEYS and type(v) is int and 0 <= v <= 2**53 - 1
                        },
                        duration_ms=max(0, duration_ms) if duration_ms is not None else None,
                    )
                )
                await session.commit()
        if stage == "result":
            # Cleanup is independent and bounded; a cleanup failure cannot turn
            # a committed journal event into a telemetry failure.
            with suppress(Exception):
                async with asyncio.timeout(0.5):
                    from lucid.activity.service import prune_activity

                    await prune_activity()
        return True
    except Exception:
        # Deliberately no exception logging: provider/DB errors can contain private data.
        return False


@dataclass
class Run:
    category: str
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    job_id: int | None = None
    parent_run_id: str | None = None
    stream_id: str | None = None
    document_id: str | None = None
    source_name: str | None = None
    document_title: str | None = None
    counts: dict[str, int] = field(default_factory=dict)
    completed_stages: set[str] = field(default_factory=set)
    telemetry_disabled: bool = False
    confirmed: bool = False
    failed: bool = False
    skipped: bool = False
    message_key: str | None = None
    started: float = field(default_factory=time.monotonic)

    async def emit(self, status: str, stage: str, **kwargs):
        if self.telemetry_disabled:
            return
        ok = await record(
            run_id=self.run_id,
            category=self.category,
            job_id=self.job_id,
            parent_run_id=self.parent_run_id,
            stream_id=self.stream_id,
            document_id=self.document_id,
            source_name=self.source_name,
            document_title=self.document_title,
            status=status,
            stage=stage,
            **kwargs,
        )
        self.telemetry_disabled = not ok


current: ContextVar[Run | None] = ContextVar("activity_run", default=None)
native_job: ContextVar[int | None] = ContextVar("activity_job", default=None)


def observe(key: str, count: int = 1):
    run = current.get()
    if run and key in COUNT_KEYS and type(count) is int and count >= 0:
        run.counts[key] = run.counts.get(key, 0) + count
        if key in {"failed", "item_errors"} and count:
            run.failed = True


def outcome(*, failed=False, skipped=False, message_key=None):
    run = current.get()
    if run:
        run.confirmed = True
        run.failed |= failed
        run.skipped |= skipped
        if message_key:
            run.message_key = message_key


async def _renew_lease(run: Run, owner: str) -> bool:
    try:
        async with asyncio.timeout(0.75):
            async with async_session() as session:
                await session.execute(text("SET LOCAL statement_timeout = '350ms'"))
                await session.execute(
                    text("""
                    UPDATE activity_runs SET lease_owner = :owner,
                        lease_until = clock_timestamp() + :seconds * interval '1 second'
                    WHERE run_id = :run_id AND terminal = false
                      AND (lease_owner IS NULL OR lease_owner = :owner)
                """),
                    {
                        "run_id": run.run_id,
                        "owner": owner,
                        "seconds": settings.worker_stale_seconds,
                    },
                )
                await session.commit()
        return True
    except Exception:
        return False


async def _keep_lease(run: Run, owner: str):
    while True:
        await asyncio.sleep(
            min(settings.worker_heartbeat_seconds, settings.worker_stale_seconds / 3)
        )
        if not await _renew_lease(run, owner):
            return


@asynccontextmanager
async def lifecycle(
    category: str, *, document_id=None, stream_id=None, source_name=None, document_title=None
):
    parent = current.get()
    # Worker wrappers are context carriers; a processing service owns its lifecycle.
    job_id = native_job.get()
    run = Run(
        category=category,
        job_id=job_id,
        run_id=f"job:{job_id}" if job_id and parent is None else str(uuid.uuid4()),
        parent_run_id=parent.run_id if parent else None,
        stream_id=str(stream_id) if stream_id else (parent.stream_id if parent else None),
        document_id=str(document_id) if document_id else None,
        source_name=source_name,
        document_title=document_title,
    )
    token = current.set(run)
    await run.emit("running", "poll" if category == "sync" else "acquire")
    lease_task = None
    if job_id is None and not run.telemetry_disabled:
        owner = str(uuid.uuid4())
        if await _renew_lease(run, owner):
            lease_task = asyncio.create_task(_keep_lease(run, owner))
    try:
        yield run
    except BaseException as exc:
        run.failed = True
        await run.emit(
            "interrupted" if isinstance(exc, asyncio.CancelledError) else "failed",
            "result",
            counts=run.counts,
            duration_ms=int((time.monotonic() - run.started) * 1000),
        )
        raise
    else:
        status = (
            "failed"
            if run.failed
            else "skipped"
            if run.skipped
            else "succeeded"
            if run.confirmed
            else "interrupted"
        )
        key = run.message_key
        if key is None:
            key = (
                (
                    "sync_failed"
                    if run.failed
                    else "sync_empty"
                    if not any(run.counts.get(key) for key in ("processed", "indexed", "captured"))
                    else "sync_succeeded"
                )
                if (category == "sync" and run.confirmed)
                else (status if category == "processing" and run.confirmed else "unconfirmed")
            )
        await run.emit(
            status,
            "result",
            counts=run.counts,
            message_key=key,
            duration_ms=int((time.monotonic() - run.started) * 1000),
        )
    finally:
        if lease_task:
            lease_task.cancel()
            with suppress(asyncio.CancelledError):
                await lease_task
        current.reset(token)
        if parent and category == "processing":
            if run.confirmed and not run.failed and run.message_key == "awaiting_understanding":
                observe("captured")
            else:
                observe(
                    "failed" if run.failed else "processed" if run.confirmed else "item_errors"
                )


@dataclass
class StageOutcome:
    status: str = "succeeded"
    message_key: str | None = None


stage_outcome: ContextVar[StageOutcome | None] = ContextVar("activity_stage_outcome", default=None)


def mark_stage_failed():
    """Signal swallowed model-output failure without copying diagnostics or changing behavior."""
    evidence = stage_outcome.get()
    if evidence:
        evidence.status = "failed"
        evidence.message_key = "fallback"


def mark_stage_skipped():
    evidence = stage_outcome.get()
    if evidence:
        evidence.status = "skipped"
        evidence.message_key = "optional_skipped"


@asynccontextmanager
async def stage(name: str):
    run = current.get()
    start = time.monotonic()
    evidence = StageOutcome()
    token = stage_outcome.set(evidence)
    if run:
        await run.emit("running", name)
    try:
        yield
    except BaseException as exc:
        if run:
            if not isinstance(exc, asyncio.CancelledError):
                observe("step_failures")
            await run.emit(
                "interrupted" if isinstance(exc, asyncio.CancelledError) else "failed",
                name,
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        raise
    else:
        if run:
            if evidence.status == "failed":
                observe("step_failures")
            run.completed_stages.add(name)
            await run.emit(
                evidence.status,
                name,
                message_key=evidence.message_key,
                duration_ms=int((time.monotonic() - start) * 1000),
            )
    finally:
        stage_outcome.reset(token)


def processing(func):
    """Wrap entry points while allowing nested shared pipeline calls to reuse a run."""
    import functools
    import inspect

    @functools.wraps(func)
    async def wrapped(*args, **kwargs):
        if (
            current.get()
            and current.get().category == "processing"
            and not current.get().confirmed
        ):
            return await func(*args, **kwargs)
        bound = inspect.signature(func).bind(*args, **kwargs).arguments
        acquired = bound.get("acquired")
        async with lifecycle(
            "processing",
            document_id=bound.get("document_id"),
            stream_id=bound.get("stream_id"),
            source_name=bound.get("source_name"),
            document_title=acquired.title if acquired else bound.get("title"),
        ):
            result = await func(*args, **kwargs)
            # Outcomes are confirmed by shared pipeline after the owning commit.
            return result

    return wrapped


def sync(func):
    import functools

    @functools.wraps(func)
    async def wrapped(stream, *args, **kwargs):
        async with lifecycle(
            "sync", stream_id=stream.id, source_name=stream.title or stream.kind.value
        ):
            return await func(stream, *args, **kwargs)

    return wrapped


def worker_task(app, **options):
    """Receive native context without changing public task/direct-call signatures."""
    import functools

    from procrastinate.job_context import JobContext

    def decorate(func):
        @functools.wraps(func)
        async def wrapped(*args, **kwargs):
            context = args[0] if args and isinstance(args[0], JobContext) else None
            token = native_job.set(context.job.id if context else None)
            try:
                return await func(*(args[1:] if context else args), **kwargs)
            finally:
                native_job.reset(token)

        return app.task(pass_context=True, **options)(wrapped)

    return decorate
