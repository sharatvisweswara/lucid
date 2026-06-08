"""Manual ingestion endpoints — URL, note, and file upload."""

import tempfile
from pathlib import Path

from fastapi import APIRouter, UploadFile
from httpx import HTTPStatusError

from hermione.api.errors import APIError
from hermione.api.schemas import IngestNoteRequest, IngestResultModel, IngestUrlRequest
from hermione.ingest.service import ingest_file as _ingest_file
from hermione.ingest.service import ingest_note as _ingest_note
from hermione.ingest.service import ingest_url as _ingest_url

router = APIRouter()


@router.post("/ingest/url", response_model=IngestResultModel)
async def ingest_url(body: IngestUrlRequest) -> IngestResultModel:
    """Ingest a URL into the knowledge base."""
    try:
        result = await _ingest_url(body.url)
    except HTTPStatusError as exc:
        raise APIError(
            "fetch_failed", f"failed to fetch URL: HTTP {exc.response.status_code}", 502
        ) from None
    return IngestResultModel(document_id=result.doc_id, status=result.status.value)


@router.post("/ingest/note", response_model=IngestResultModel)
async def ingest_note(body: IngestNoteRequest) -> IngestResultModel:
    """Ingest a short note into the knowledge base."""
    result = await _ingest_note(body.text, title=body.title)
    return IngestResultModel(document_id=result.doc_id, status=result.status.value)


@router.post("/ingest/file", response_model=IngestResultModel)
async def ingest_file(file: UploadFile) -> IngestResultModel:
    """Ingest an uploaded file through the standard file pipeline (multipart upload)."""
    suffix = Path(file.filename or "upload").suffix
    contents = await file.read()
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(contents)
        tmp_path = tmp.name
    try:
        result = await _ingest_file(tmp_path)
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    return IngestResultModel(document_id=result.doc_id, status=result.status.value)
