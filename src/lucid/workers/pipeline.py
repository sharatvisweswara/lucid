"""Background worker tasks for document processing."""

import uuid

from lucid.activity.recording import worker_task
from lucid.ingest.service import (
    ingest_file,
    ingest_note,
    ingest_url,
    process_file_document,
    process_url_document,
)
from lucid.workers import app


@worker_task(app, name="process_url")
async def process_url(url: str) -> str:
    """Ingest and process a URL in the background (CLI/legacy path)."""
    result = await ingest_url(url)
    return str(result.doc_id)


@worker_task(app, name="process_file")
async def process_file(path: str) -> str:
    """Ingest and process a file in the background (CLI/legacy path)."""
    result = await ingest_file(path)
    return str(result.doc_id)


@worker_task(app, name="process_note")
async def process_note(text: str, title: str = "") -> str:
    """Ingest and process a note in the background (CLI/legacy path)."""
    result = await ingest_note(text, title=title or None)
    return str(result.doc_id)


@worker_task(app, name="ingest_url_by_id", queue="understanding")
async def ingest_url_by_id(document_id: str) -> None:
    """Fetch and process a pending URL document created by the API."""
    await process_url_document(uuid.UUID(document_id))


@worker_task(app, name="ingest_document_by_id", queue="understanding")
async def ingest_document_by_id(document_id: str) -> None:
    """Process a pending file document whose raw bytes are already stored."""
    await process_file_document(uuid.UUID(document_id))


@worker_task(app, name="reprocess_document_by_id", queue="understanding")
async def reprocess_document_by_id(document_id: str) -> None:
    """Re-run the full pipeline for an existing document."""
    from lucid.ingest.service import reprocess_document

    await reprocess_document(uuid.UUID(document_id), pending_only=True)


@worker_task(app, name="understand_document_by_id", queue="understanding")
async def understand_document_by_id(
    run_id: str,
    document_id: str,
    request_generation: int,
    requested_stage: str = "all",
    class_ids: list[str] | None = None,
) -> None:
    from lucid.db import async_session
    from lucid.models.knowledge import UnderstandingRun
    from lucid.understanding.service import process_understanding

    await process_understanding(
        uuid.UUID(run_id),
        requested_stage=requested_stage,
        request_generation=request_generation,
        class_ids=class_ids,
    )
    async with async_session() as session:
        run = await session.get(UnderstandingRun, uuid.UUID(run_id))
        if (
            run
            and run.request_generation == request_generation
            and run.status in {"failed", "partial", "cancelled"}
        ):
            raise RuntimeError("Understanding did not finish. Retry the document analysis.")


@worker_task(app, name="bootstrap_required_understanding", queue="understanding")
async def bootstrap_required_understanding(document_id: str) -> None:
    """Resume an incomplete pre-upgrade input from retained source evidence."""
    from lucid.understanding.backfill import bootstrap

    await bootstrap(document_id)
