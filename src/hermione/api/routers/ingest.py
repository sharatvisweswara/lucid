"""Manual ingestion endpoints — URL, note, and file upload."""

from fastapi import APIRouter, UploadFile

from hermione.api.schemas import IngestNoteRequest, IngestResultModel, IngestUrlRequest
from hermione.ingest.service import (
    create_pending_file_document,
    create_pending_url_document,
)
from hermione.ingest.service import (
    ingest_note as _ingest_note,
)
from hermione.workers.pipeline import ingest_document_by_id, ingest_url_by_id

router = APIRouter()


@router.post("/ingest/url", response_model=IngestResultModel, status_code=202)
async def ingest_url(body: IngestUrlRequest) -> IngestResultModel:
    """Accept a URL for ingestion; returns immediately with status='pending'."""
    doc_id = await create_pending_url_document(body.url)
    await ingest_url_by_id.defer_async(document_id=str(doc_id))
    return IngestResultModel(id=doc_id, status="pending")


@router.post("/ingest/note", response_model=IngestResultModel)
async def ingest_note(body: IngestNoteRequest) -> IngestResultModel:
    """Ingest a short note synchronously (no network fetch or heavy parsing)."""
    result = await _ingest_note(body.text, title=body.title)
    return IngestResultModel(id=result.doc_id, status=result.status.value)


@router.post("/ingest/file", response_model=IngestResultModel, status_code=202)
async def ingest_file(file: UploadFile) -> IngestResultModel:
    """Accept a file upload for ingestion; returns immediately with status='pending'."""
    filename = file.filename or "upload"
    contents = await file.read()
    doc_id = await create_pending_file_document(contents, filename)
    await ingest_document_by_id.defer_async(document_id=str(doc_id))
    return IngestResultModel(id=doc_id, status="pending")
