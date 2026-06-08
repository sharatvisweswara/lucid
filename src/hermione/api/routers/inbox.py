"""Inbox endpoints — triage feed plus admit/reject of quarantined items."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.api.schemas import (
    InboxDocumentModel,
    InboxItemModel,
    InboxResponseModel,
    RejectRequest,
)
from hermione.triage.service import FeedItem, admit_quarantined, get_inbox_feed, reject_quarantined

router = APIRouter()

_SEGMENTS = {"all", "quarantine"}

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

    ``all`` and per-stream (via ``stream``) list indexed stream documents
    newest-first; ``quarantine`` lists quarantined ledger rows.
    """
    if segment not in _SEGMENTS:
        raise APIError(
            "invalid_segment", f"unknown segment {segment!r}; valid: all, quarantine", 400
        )
    stream_id = parse_uuid(stream, "stream") if stream else None
    items = await get_inbox_feed(segment=segment, stream_id=stream_id, limit=limit)
    return InboxResponseModel(items=[_to_inbox_item(i) for i in items], cursor=None)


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


# TODO(handled_state): POST /api/inbox/{document_id}/archive — omitted by design.
# Archiving (and read/unread) needs a `handled_state` column on `documents` plus an
# Alembic migration, which is a separate pending decision. GET /api/capabilities
# returns handled_state=false until that lands.
