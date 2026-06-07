import uuid
from dataclasses import dataclass

from sqlalchemy import select

from hermione.db import async_session
from hermione.models.knowledge import Document, DocumentStatus


@dataclass
class DocumentSummary:
    """Minimal document record for listing."""

    document_id: uuid.UUID
    title: str
    status: str


async def list_documents(
    limit: int = 50,
    status: DocumentStatus | None = None,
) -> list[DocumentSummary]:
    """Return documents ordered by ID, optionally filtered by status."""
    async with async_session() as session:
        q = select(Document.id, Document.title, Document.status)
        if status is not None:
            q = q.where(Document.status == status)
        q = q.order_by(Document.id).limit(limit)
        rows = await session.execute(q)
        return [
            DocumentSummary(document_id=row.id, title=row.title, status=row.status.value)
            for row in rows
        ]
