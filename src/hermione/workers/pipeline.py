"""Background worker tasks for document processing."""

import uuid

from hermione.ingest.acquire import acquire_file, acquire_note, acquire_url
from hermione.ingest.service import ingest_and_process, process_file_document, process_url_document
from hermione.workers import app


@app.task(name="process_url")
async def process_url(url: str) -> str:
    """Ingest and process a URL in the background (CLI/legacy path)."""
    acquired = await acquire_url(url)
    doc_id, _ = await ingest_and_process(acquired, source_name="url")
    return str(doc_id)


@app.task(name="process_file")
async def process_file(path: str) -> str:
    """Ingest and process a file in the background (CLI/legacy path)."""
    acquired = acquire_file(path)
    doc_id, _ = await ingest_and_process(acquired, source_name="file")
    return str(doc_id)


@app.task(name="process_note")
async def process_note(text: str, title: str = "") -> str:
    """Ingest and process a note in the background (CLI/legacy path)."""
    acquired = acquire_note(text, title=title or None)
    doc_id, _ = await ingest_and_process(acquired, source_name="note", note_text=text)
    return str(doc_id)


@app.task(name="ingest_url_by_id", queue="ingest")
async def ingest_url_by_id(document_id: str) -> None:
    """Fetch and process a pending URL document created by the API."""
    await process_url_document(uuid.UUID(document_id))


@app.task(name="ingest_document_by_id", queue="ingest")
async def ingest_document_by_id(document_id: str) -> None:
    """Process a pending file document whose raw bytes are already stored."""
    await process_file_document(uuid.UUID(document_id))


@app.task(name="reprocess_document_by_id", queue="ingest")
async def reprocess_document_by_id(document_id: str) -> None:
    """Re-run the full pipeline for an existing document."""
    from hermione.ingest.service import reprocess_document

    await reprocess_document(uuid.UUID(document_id))
