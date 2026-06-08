"""Inbox endpoints — triage feed plus admit/reject of quarantined items."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.api.schemas import FeedItemModel, IngestResultModel, RejectRequest
from hermione.docs.service import get_document
from hermione.models.knowledge import DocumentStatus
from hermione.triage.service import admit_quarantined, get_inbox_feed, reject_quarantined

router = APIRouter()

_SEGMENTS = {"all", "quarantine"}


@router.get("/inbox", response_model=list[FeedItemModel])
async def get_inbox(
    segment: str = "all",
    stream: str | None = None,
    cursor: str | None = None,  # noqa: ARG001 — reserved for future keyset pagination
    limit: int = 50,
) -> list[FeedItemModel]:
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
    return [FeedItemModel.model_validate(i) for i in items]


@router.post("/inbox/{ledger_id}/admit", response_model=IngestResultModel)
async def admit(ledger_id: int) -> IngestResultModel:
    """Admit a quarantined item: re-fetch, ingest, and return the new document."""
    try:
        doc_id = await admit_quarantined(ledger_id)
    except RuntimeError as exc:
        raise APIError("admit_failed", str(exc), 409) from None
    doc = await get_document(doc_id)
    status = doc.status if doc else DocumentStatus.pending.value
    return IngestResultModel(document_id=doc_id, status=status)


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
