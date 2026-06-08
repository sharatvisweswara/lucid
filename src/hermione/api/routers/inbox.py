"""Inbox endpoints — triage feed plus archive/unarchive and admit/reject of quarantined items."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.api.schemas import (
    InboxDocumentModel,
    InboxItemModel,
    InboxResponseModel,
    RejectRequest,
)
from hermione.docs.service import archive_document, unarchive_document
from hermione.triage.service import FeedItem, admit_quarantined, get_inbox_feed, reject_quarantined

router = APIRouter()

_SEGMENTS = {"all", "quarantine", "archived"}

# Map triage service disposition values to the frontend's InboxItem.disposition values.
# "indexed" → None (omit the field); "quarantined" → "pending" (awaiting decision).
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
            source_name=item.origin or "",
            stream_id=str(item.stream_id) if item.stream_id else None,
            external_id=item.external_id,
            created_at=ts,
            updated_at=ts,
        ),
        archived_at=archived_at,
        triage_labels=item.labels or [],
        classifier_score=classifier_score,
        disposition=disposition,
    )


@router.get("/inbox", response_model=InboxResponseModel)
async def get_inbox(
    segment: str = "all",
    stream: str | None = None,
    cursor: str | None = None,  # noqa: ARG001 — reserved for future keyset pagination
    limit: int = 50,
) -> InboxResponseModel:
    """Return the inbox feed for a segment.

    ``all`` lists active (non-archived) items from inbox-mode streams newest-first;
    ``archived`` lists archived items newest-archived-first;
    ``quarantine`` lists quarantined ledger rows from inbox-mode streams.
    """
    if segment not in _SEGMENTS:
        raise APIError(
            "invalid_segment",
            f"unknown segment {segment!r}; valid: all, quarantine, archived",
            400,
        )
    stream_id = parse_uuid(stream, "stream") if stream else None
    items = await get_inbox_feed(segment=segment, stream_id=stream_id, limit=limit)
    return InboxResponseModel(items=[_to_inbox_item(i) for i in items], cursor=None)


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


@router.post("/inbox/{ledger_id}/admit")
async def admit(ledger_id: int) -> dict:
    """Admit a quarantined item: re-fetch, ingest, and return the new document."""
    try:
        await admit_quarantined(ledger_id)
    except RuntimeError as exc:
        raise APIError("admit_failed", str(exc), 409) from None
    return {"admitted": True}


@router.post("/inbox/{ledger_id}/reject")
async def reject(ledger_id: int, body: RejectRequest) -> dict:
    """Reject a quarantined item under review, recording the reason."""
    try:
        await reject_quarantined(ledger_id, body.reason)
    except RuntimeError as exc:
        raise APIError("reject_failed", str(exc), 409) from None
    return {"rejected": True}
