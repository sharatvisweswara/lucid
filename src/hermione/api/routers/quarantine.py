"""Quarantine adjudication endpoints — separate from the inbox."""

from fastapi import APIRouter

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.api.schemas import (
    QuarantineItemModel,
    QuarantineResponse,
    RejectRequest,
)
from hermione.triage.service import (
    admit_quarantined,
    get_quarantine_item,
    get_quarantine_queue,
    reject_quarantined,
    unreject_quarantined,
)

router = APIRouter()


def _to_item(row) -> QuarantineItemModel:
    return QuarantineItemModel(
        ledger_id=row.ledger_id,
        stream_id=str(row.stream_id),
        stream_title=row.stream_title,
        external_id=row.external_id,
        subject=row.subject,
        sender=row.sender,
        scores=row.scores or {},
        labels=row.labels or [],
        decided_by_rule=row.decided_by_rule,
        decided_at=row.decided_at,
        message_preview=getattr(row, "message_preview", None),
        shadow_decision=getattr(row, "shadow_decision", None),
    )


@router.get("/quarantine", response_model=QuarantineResponse)
async def list_quarantine(
    stream: str | None = None,
    cursor: str | None = None,  # noqa: ARG001 — reserved for future keyset pagination
    limit: int = 50,
) -> QuarantineResponse:
    """List quarantined items from all streams (no mode filter)."""
    stream_id = parse_uuid(stream, "stream") if stream else None
    rows = await get_quarantine_queue(stream_id=stream_id, limit=limit)
    return QuarantineResponse(items=[_to_item(r) for r in rows], cursor=None)


@router.get("/quarantine/{ledger_id}", response_model=QuarantineItemModel)
async def get_quarantine(ledger_id: int) -> QuarantineItemModel:
    """Return full detail for a single quarantined item."""
    row = await get_quarantine_item(ledger_id)
    if row is None:
        raise APIError("not_found", f"quarantine item {ledger_id} not found", 404)
    return _to_item(row)


@router.post("/quarantine/{ledger_id}/admit")
async def admit(ledger_id: int) -> dict:
    """Admit a quarantined item: re-fetch from IMAP, ingest, and return the new document id."""
    try:
        doc_id = await admit_quarantined(ledger_id)
    except RuntimeError as exc:
        raise APIError("admit_failed", str(exc), 409) from None
    return {"admitted": True, "document_id": str(doc_id)}


@router.post("/quarantine/{ledger_id}/reject")
async def reject(ledger_id: int, body: RejectRequest) -> dict:
    """Reject a quarantined item under review, recording the reason."""
    try:
        await reject_quarantined(ledger_id, body.reason)
    except RuntimeError as exc:
        raise APIError("reject_failed", str(exc), 409) from None
    return {"rejected": True}


@router.post("/quarantine/{ledger_id}/unreject")
async def unreject(ledger_id: int) -> dict:
    """Undo a reject: restore a rejected item to the quarantine queue."""
    try:
        await unreject_quarantined(ledger_id)
    except RuntimeError as exc:
        raise APIError("unreject_failed", str(exc), 409) from None
    return {"unrejected": True}
