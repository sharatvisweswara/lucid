"""Processing queue endpoint — documents currently pending, processing, or failed."""

from fastapi import APIRouter

from hermione.api.schemas import DocumentSummary, LibraryDocumentModel
from hermione.docs.service import query_processing_queue

router = APIRouter()


@router.get("/processing-queue", response_model=list[LibraryDocumentModel])
async def get_processing_queue() -> list[LibraryDocumentModel]:
    """Return all pending, processing, and failed documents ordered by created_at desc."""
    rows = await query_processing_queue()
    return [
        LibraryDocumentModel(
            id=r.document_id,
            title=r.title,
            status=r.status,
            content_type=r.content_type,
            source_name=r.source_kind,
            source_meta=r.source_meta,
            url=r.url,
            external_id=r.external_id,
            created_at=r.created_at,
            updated_at=r.updated_at,
            summary=DocumentSummary(abstract=r.abstract, summary=r.summary)
            if r.abstract is not None or r.summary is not None
            else None,
            error_message=r.error_message,
        )
        for r in rows
    ]
