"""Document endpoints — detail, entities, links, reprocess, delete."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.api.schemas import (
    DocumentDetailModel,
    DocumentLinkModel,
    DocumentSummary,
    EntityModel,
)
from hermione.docs.service import delete_document, get_document
from hermione.graph.service import get_document_entities, get_document_links
from hermione.ingest.service import ReprocessEligibility, mark_failed_document_pending
from hermione.workers.pipeline import reprocess_document_by_id

router = APIRouter()


def _doc_model(doc) -> DocumentDetailModel:
    """Build a DocumentDetailModel from a DocumentDetail service dataclass."""
    return DocumentDetailModel(
        id=doc.document_id,
        title=doc.title,
        status=doc.status,
        content_type=doc.content_type,
        summary=DocumentSummary(abstract=doc.abstract, summary=doc.summary)
        if (doc.abstract or doc.summary)
        else None,
        normalized_content=doc.normalized_content,
        error_message=doc.error_message,
        source_name=doc.source_kind,
        source_meta=doc.source_meta or {},
        url=doc.url,
        external_id=doc.external_id,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


@router.get("/documents/{document_id}", response_model=DocumentDetailModel)
async def get_document_detail(document_id: str) -> DocumentDetailModel:
    """Return a single document with its summary, source kind, and metadata."""
    doc = await get_document(parse_uuid(document_id))
    if doc is None:
        raise APIError("not_found", f"document {document_id} not found", 404)
    return _doc_model(doc)


@router.get("/documents/{document_id}/entities", response_model=list[EntityModel])
async def document_entities(document_id: str) -> list[EntityModel]:
    """Return the entities extracted from a document."""
    results = await get_document_entities(parse_uuid(document_id))
    return [EntityModel.model_validate(r) for r in results]


@router.get("/documents/{document_id}/links", response_model=list[DocumentLinkModel])
async def document_links(document_id: str) -> list[DocumentLinkModel]:
    """Return the typed links for a document (incoming and outgoing)."""
    results = await get_document_links(parse_uuid(document_id))
    return [DocumentLinkModel.model_validate(r) for r in results]


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=DocumentDetailModel,
    status_code=202,
)
async def reprocess(document_id: str) -> DocumentDetailModel:
    """Queue a reprocess job for a failed document and return it in pending state.

    Only documents currently in ``failed`` status may be reprocessed; a
    document in any other status yields a 409 ``not_failed`` error.
    """
    doc_uuid = parse_uuid(document_id)
    eligibility = await mark_failed_document_pending(doc_uuid)
    if eligibility is ReprocessEligibility.not_found:
        raise APIError("not_found", f"document {document_id} not found", 404)
    if eligibility is ReprocessEligibility.not_failed:
        raise APIError(
            "not_failed",
            f"document {document_id} is not in failed status",
            409,
        )
    await reprocess_document_by_id.defer_async(document_id=document_id)
    updated = await get_document(doc_uuid)
    if updated is None:  # pragma: no cover - deleted concurrently
        raise APIError("not_found", f"document {document_id} not found", 404)
    return _doc_model(updated)


@router.delete("/documents/{document_id}")
async def delete(document_id: str) -> dict:
    """Delete a document and its derived rows (chunks, summary, links, entity links)."""
    deleted = await delete_document(parse_uuid(document_id))
    if not deleted:
        raise APIError("not_found", f"document {document_id} not found", 404)
    return {"deleted": True}
