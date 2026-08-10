"""Inbox endpoints — triage feed plus archive/unarchive."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.api.schemas import (
    DocumentSummary,
    InboxBatchActionRequest,
    InboxBatchActionResponse,
    InboxDocumentModel,
    InboxItemModel,
    InboxResponseModel,
)
from hermione.docs.service import (
    InboxTransitionError,
    archive_document,
    transition_inbox_documents,
    unarchive_document,
)
from hermione.triage.service import FeedItem, get_inbox_feed

router = APIRouter()

_SEGMENTS = {"all", "archived"}

# Map triage service disposition values to the frontend's InboxItem.disposition values.
# "indexed" → None (omit the field).
_DISP_MAP: dict[str, str | None] = {
    "quarantined": "pending",
    "indexed": None,
    "admitted": "admitted",
    "rejected": "rejected",
}


def _to_inbox_item(item: FeedItem) -> InboxItemModel:
    """Convert a FeedItem service dataclass to the InboxItemModel response shape."""
    # Quarantined items have no document yet; use ledger_id string as document.id so
    # the frontend can pass it back to the admit/reject endpoints.
    doc_id = str(item.document_id) if item.document_id else str(item.ledger_id or "")
    classifier_score = max(item.scores.values()) if item.scores else None
    disposition = _DISP_MAP.get(item.disposition or "")
    ts = item.created_at.isoformat() if item.created_at else ""
    archived_at = item.archived_at.isoformat() if item.archived_at else None
    return InboxItemModel(
        document=InboxDocumentModel(
            id=doc_id,
            title=item.title,
            status=item.status or "pending",
            content_type="",
            source_name=item.source_name or "",
            source_meta=item.source_meta or {},
            url=item.url,
            stream_id=str(item.stream_id) if item.stream_id else None,
            stream_kind=item.stream_kind,
            external_id=item.external_id,
            created_at=ts,
            updated_at=ts,
            summary=DocumentSummary(summary=item.doc_summary) if item.doc_summary else None,
        ),
        archived_at=archived_at,
        triage_labels=item.labels or [],
        classifier_score=classifier_score,
        decided_by_rule=item.decided_by_rule,
        disposition=disposition,
    )


@router.get("/inbox", response_model=InboxResponseModel)
async def get_inbox(
    segment: str = "all",
    stream: str | None = None,
    label: str | None = None,
    cursor: str | None = None,  # noqa: ARG001 — reserved for future keyset pagination
    limit: int = 50,
) -> InboxResponseModel:
    """Return the inbox feed for a segment.

    ``all`` lists active (non-archived) items from inbox-mode streams newest-first;
    ``archived`` lists archived items newest-archived-first.
    When ``label`` is provided only items carrying that triage label are returned.
    """
    if segment not in _SEGMENTS:
        raise APIError(
            "invalid_segment",
            f"unknown segment {segment!r}; valid: all, archived",
            400,
        )
    stream_id = parse_uuid(stream, "stream") if stream else None
    items = await get_inbox_feed(segment=segment, stream_id=stream_id, label=label, limit=limit)
    return InboxResponseModel(items=[_to_inbox_item(i) for i in items], cursor=None)


async def _transition_batch(
    request: InboxBatchActionRequest, *, archived: bool
) -> InboxBatchActionResponse:
    try:
        affected_ids = await transition_inbox_documents(request.document_ids, archived=archived)
    except InboxTransitionError as exc:
        raise APIError("invalid_inbox_transition", str(exc), 409) from exc
    return InboxBatchActionResponse(affected_document_ids=affected_ids)


@router.post("/inbox/archive", response_model=InboxBatchActionResponse)
async def archive_batch(request: InboxBatchActionRequest) -> InboxBatchActionResponse:
    """Atomically archive active documents from inbox-mode streams."""
    return await _transition_batch(request, archived=True)


@router.post("/inbox/unarchive", response_model=InboxBatchActionResponse)
async def unarchive_batch(request: InboxBatchActionRequest) -> InboxBatchActionResponse:
    """Atomically restore archived documents from inbox-mode streams."""
    return await _transition_batch(request, archived=False)


@router.post("/inbox/{document_id}/archive")
async def archive(document_id: str) -> dict:
    """Archive a document: sets archived_at to now."""
    doc_id = parse_uuid(document_id, "document")
    found = await archive_document(doc_id)
    if not found:
        raise APIError("not_found", f"document {document_id} not found", 404)
    return {"archived": True}


@router.post("/inbox/{document_id}/unarchive")
async def unarchive(document_id: str) -> dict:
    """Unarchive a document: clears archived_at."""
    doc_id = parse_uuid(document_id, "document")
    found = await unarchive_document(doc_id)
    if not found:
        raise APIError("not_found", f"document {document_id} not found", 404)
    return {"unarchived": True}
