"""Background worker tasks for document processing."""

from hermione.ingest.acquire import acquire_file, acquire_note, acquire_url
from hermione.ingest.service import ingest_and_process
from hermione.workers import app


@app.task(name="process_url")
async def process_url(url: str) -> str:
    """Ingest and process a URL in the background."""
    acquired = await acquire_url(url)
    doc_id, _ = await ingest_and_process(acquired, source_name="url")
    return str(doc_id)


@app.task(name="process_file")
async def process_file(path: str) -> str:
    """Ingest and process a file in the background."""
    acquired = acquire_file(path)
    doc_id, _ = await ingest_and_process(acquired, source_name="file")
    return str(doc_id)


@app.task(name="process_note")
async def process_note(text: str, title: str = "") -> str:
    """Ingest and process a note in the background."""
    acquired = acquire_note(text, title=title or None)
    doc_id, _ = await ingest_and_process(acquired, source_name="note", note_text=text)
    return str(doc_id)
