"""Derived answers must not remain current after their confirmed inputs change."""

import uuid

from sqlalchemy import or_, select, update

from hermione.associations.context import answer_context
from hermione.models.knowledge import Document, IntelligenceSession
from hermione.understanding.evidence import fingerprint

CHANGED = "This answer needs updating. Ask again to use the latest sources and connections."


class ConnectionContextChanged(RuntimeError):
    def __init__(self):
        super().__init__(CHANGED)


async def invalidate_answers(session, document_ids):
    if not document_ids:
        return
    conditions = [
        IntelligenceSession.result["citations"].contains([{"document_id": str(key)}])
        for key in set(document_ids)
    ]
    await session.execute(
        update(IntelligenceSession)
        .where(
            IntelligenceSession.mode == "ask",
            IntelligenceSession.status == "ready",
            or_(*conditions),
        )
        .values(
            status="failed", result=None, error=CHANGED, preview="Connections changed — ask again"
        )
    )


async def current(session, metadata, *, lock=False):
    try:
        ids = sorted({uuid.UUID(value) for value in metadata["document_ids"]})
    except (KeyError, ValueError, TypeError, AttributeError):
        return False
    if len(ids) > 100:
        return False
    stmt = select(Document.id).where(Document.id.in_(ids)).order_by(Document.id)
    if lock:
        stmt = stmt.with_for_update()
    present = list(await session.scalars(stmt))
    if present != ids:
        return False
    return fingerprint(await answer_context(session, ids)) == metadata.get("fingerprint")
