"""Document endpoints — detail, entities, links, reprocess, delete."""

from typing import Literal

from fastapi import APIRouter, Request

from lucid.api.errors import APIError
from lucid.api.routers._common import parse_uuid
from lucid.api.schemas import (
    DocumentDetailModel,
    DocumentLinkModel,
    DocumentSummary,
    EntityModel,
)
from lucid.docs.service import delete_document, get_document, get_document_status
from lucid.graph.service import get_document_entities, get_document_links
from lucid.ingest.service import ReprocessEligibility, mark_failed_document_pending
from lucid.models.knowledge import DocumentStatus
from lucid.workers.pipeline import reprocess_document_by_id

router = APIRouter()


@router.get("/documents/{document_id}/understanding")
async def document_understanding(document_id: str, include_raw: bool = False) -> dict:
    from lucid.understanding.service import get_understanding

    result = await get_understanding(parse_uuid(document_id), include_raw=include_raw)
    if result is None:
        raise APIError("not_found", "Document not found", 404)
    return result


SUPERSEDED_CAPTURE_MESSAGE = (
    "This interrupted capture was superseded by the source’s current record."
)


@router.post("/documents/{document_id}/understanding/retry", status_code=202)
async def retry_document_understanding(
    document_id: str, stage: Literal["all", "extraction", "summary", "entities"] = "all"
) -> dict:
    from lucid.understanding.service import get_understanding, retry_understanding

    identifier = parse_uuid(document_id)
    result = await get_understanding(identifier)
    if result is None:
        raise APIError("not_found", "Document not found", 404)
    try:
        run_id = await retry_understanding(identifier, stage)
    except ValueError as exc:
        messages = {
            "superseded_source_capture": SUPERSEDED_CAPTURE_MESSAGE,
            "source_unavailable": (
                "The original source content is not available. "
                "Reimport this document to analyze it."
            ),
            "source_processing": (
                "This document is still processing. Try analysis when processing has finished."
            ),
            "source_changed": "The source changed while preparing analysis. Try again.",
        }
        if str(exc) in messages:
            raise APIError(str(exc), messages[str(exc)], 409) from None
        raise APIError(
            "stage_inputs_unavailable",
            "Run analysis first; the selected stage has no current inputs",
            409,
        ) from None
    except RuntimeError:
        raise APIError(
            "queue_unavailable", "Analysis could not be queued; check worker availability", 503
        ) from None
    updated = await get_understanding(identifier)
    if run_id is None or updated is None:
        raise APIError("not_found", "Document not found", 404)
    return {"run_id": str(run_id), "status": updated["status"]}


@router.post("/documents/{document_id}/understanding/corrections")
async def correct_document_understanding(document_id: str, request: Request) -> dict:
    from lucid.understanding.corrections import CorrectionError
    from lucid.understanding.service import correct_understanding
    from lucid.understanding.validation import strict_json

    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 200_000:
            raise APIError("invalid_request", "This edit is too large", 413)
    try:
        payload = strict_json(body.decode())
        if not isinstance(payload, dict):
            raise ValueError()
    except (ValueError, UnicodeDecodeError):
        raise APIError("invalid_request", "This edit could not be read", 400) from None
    try:
        result = await correct_understanding(parse_uuid(document_id), payload)
    except CorrectionError as exc:
        code = str(exc)
        messages = {
            "edit_conflict": (
                "This analysis changed. Reload it before saving; your draft is still open."
            ),
            "idempotency_conflict": (
                "This save was already used for a different edit. Reload and try again."
            ),
            "source_changed": (
                "The original content changed. Review your edit against the new source."
            ),
            "analysis_busy": (
                "Analysis is running. Save categories first; extract details when it finishes."
            ),
            "queue_unavailable": (
                "Details could not be queued. Your edit has not been saved; try again."
            ),
            "stage_inputs_unavailable": (
                "Run analysis before extracting details for the added category."
            ),
        }
        raise APIError(
            code,
            messages.get(code, "Check the edited fields and try again"),
            409 if code in messages else 400,
        ) from None
    except ValueError:
        raise APIError(
            "stage_inputs_unavailable", "Run analysis before extracting added details", 409
        ) from None
    if result is None:
        raise APIError("not_found", "Document not found", 404)
    return result


def _doc_model(doc) -> DocumentDetailModel:
    """Build a DocumentDetailModel from a DocumentDetail service dataclass."""
    return DocumentDetailModel(
        id=doc.document_id,
        title=doc.title,
        status=doc.status,
        processing_stage=doc.processing_stage,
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


async def _require_completed_graph(document_id):
    identifier = parse_uuid(document_id)
    status = await get_document_status(identifier)
    if status is not None and status != DocumentStatus.ready:
        raise APIError(
            "understanding_incomplete",
            f"Document understanding is incomplete ({status.value}).",
            409,
        )
    return identifier


@router.get("/documents/{document_id}/entities", response_model=list[EntityModel])
async def document_entities(document_id: str) -> list[EntityModel]:
    """Return the entities extracted from a document."""
    results = await get_document_entities(await _require_completed_graph(document_id))
    return [EntityModel.model_validate(r) for r in results]


@router.get("/documents/{document_id}/links", response_model=list[DocumentLinkModel])
async def document_links(document_id: str) -> list[DocumentLinkModel]:
    """Return the typed links for a document (incoming and outgoing)."""
    results = await get_document_links(
        await _require_completed_graph(document_id), ready_only=True
    )
    return [DocumentLinkModel.model_validate(r) for r in results]


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=DocumentDetailModel,
    status_code=202,
)
async def reprocess(document_id: str) -> DocumentDetailModel:
    """Resume the failed ingestion stage and return the latest document state.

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
    if eligibility is ReprocessEligibility.superseded_source_capture:
        raise APIError("superseded_source_capture", SUPERSEDED_CAPTURE_MESSAGE, 409)
    if eligibility is ReprocessEligibility.retry_understanding:
        await retry_document_understanding(document_id, "all")
    else:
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
