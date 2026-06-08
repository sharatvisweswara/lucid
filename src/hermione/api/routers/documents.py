"""Document endpoints — detail, entities, links, reprocess, delete."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.api.schemas import (
    DocumentDetailModel,
    DocumentLinkModel,
    EntityModel,
)
from hermione.docs.service import delete_document, get_document
from hermione.graph.service import get_document_entities, get_document_links
from hermione.ingest.service import reprocess_document

router = APIRouter()


@router.get("/documents/{document_id}", response_model=DocumentDetailModel)
async def get_document_detail(document_id: str) -> DocumentDetailModel:
    """Return a single document with its summary, source kind, and metadata."""
    doc = await get_document(parse_uuid(document_id))
    if doc is None:
        raise APIError("not_found", f"document {document_id} not found", 404)
    return DocumentDetailModel.model_validate(doc)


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


@router.post("/documents/{document_id}/reprocess", response_model=DocumentDetailModel)
async def reprocess(document_id: str) -> DocumentDetailModel:
    """Re-run the processing pipeline for a document and return its updated record."""
    doc_uuid = parse_uuid(document_id)
    result = await reprocess_document(doc_uuid)
    if result is None:
        raise APIError("not_found", f"document {document_id} not found", 404)
    updated = await get_document(doc_uuid)
    if updated is None:  # pragma: no cover - deleted concurrently
        raise APIError("not_found", f"document {document_id} not found", 404)
    return DocumentDetailModel.model_validate(updated)


@router.delete("/documents/{document_id}")
async def delete(document_id: str) -> dict:
    """Delete a document and its derived rows (chunks, summary, links, entity links)."""
    deleted = await delete_document(parse_uuid(document_id))
    if not deleted:
        raise APIError("not_found", f"document {document_id} not found", 404)
    return {"deleted": True}
