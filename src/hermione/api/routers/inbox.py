"""Inbox endpoints — triage feed plus archive/unarchive."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.api.schemas import (
    CancelSnoozeRequest,
    DocumentSummary,
    InboxBatchActionRequest,
    InboxBatchActionResponse,
    InboxDocumentModel,
    InboxItemModel,
    InboxResponseModel,
    SnoozeRequest,
    SnoozeResponse,
)
from hermione.docs.service import (
    InboxDocumentNotFoundError,
    InboxTransitionError,
    SnoozeChangedError,
    SnoozeTimeError,
    archive_document,
    cancel_inbox_snooze,
    snooze_inbox_document,
    transition_inbox_documents,
    unarchive_document,
)
from hermione.triage.service import FeedItem, get_inbox_feed

router = APIRouter()

_SEGMENTS = {"all", "archived", "snoozed"}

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
    snoozed_until = item.snoozed_until.isoformat() if item.snoozed_until else None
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
        snoozed_until=snoozed_until,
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
            f"unknown segment {segment!r}; valid: all, archived, snoozed",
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


@router.post("/inbox/{document_id}/snooze", response_model=SnoozeResponse)
async def snooze(document_id: str, request: SnoozeRequest) -> SnoozeResponse:
    """Create or conditionally replace an active Inbox document's schedule."""
    try:
        until = await snooze_inbox_document(
            parse_uuid(document_id, "document"),
            until=request.snoozed_until,
            expected_until=request.expected_snoozed_until,
        )
    except InboxDocumentNotFoundError as exc:
        raise APIError("not_found", str(exc), 404) from exc
    except SnoozeTimeError as exc:
        raise APIError("invalid_snooze_time", str(exc), 422) from exc
    except SnoozeChangedError as exc:
        raise APIError("snooze_changed", str(exc), 409) from exc
    except InboxTransitionError as exc:
        raise APIError("invalid_inbox_transition", str(exc), 409) from exc
    return SnoozeResponse(snoozed_until=until)


@router.delete("/inbox/{document_id}/snooze")
async def cancel_snooze(document_id: str, request: CancelSnoozeRequest) -> dict:
    """Conditionally cancel the currently scheduled Inbox reminder."""
    try:
        await cancel_inbox_snooze(
            parse_uuid(document_id, "document"),
            expected_until=request.expected_snoozed_until,
        )
    except InboxDocumentNotFoundError as exc:
        raise APIError("not_found", str(exc), 404) from exc
    except SnoozeTimeError as exc:
        raise APIError("invalid_snooze_time", str(exc), 422) from exc
    except SnoozeChangedError as exc:
        raise APIError("snooze_changed", str(exc), 409) from exc
    except InboxTransitionError as exc:
        raise APIError("invalid_inbox_transition", str(exc), 409) from exc
    return {"unsnoozed": True}
