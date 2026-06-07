import uuid
from dataclasses import dataclass

from sqlalchemy import select

from hermione.db import async_session
from hermione.models.knowledge import Document, DocumentStatus, Source, Summary


@dataclass
class DocumentSummary:
    """Minimal document record for listing."""

    document_id: uuid.UUID
    title: str
    status: str


async def list_documents(
    limit: int = 50,
    status: DocumentStatus | None = None,
    source_type: str | None = None,
) -> list[DocumentSummary]:
    """Return documents ordered by ID, optionally filtered by status and/or source type."""
    async with async_session() as session:
        q = select(Document.id, Document.title, Document.status)
        if source_type is not None:
            q = q.join(Source, Source.id == Document.source_id).where(
                Source.name == source_type
            )
        if status is not None:
            q = q.where(Document.status == status)
        q = q.order_by(Document.id).limit(limit)
        rows = await session.execute(q)
        return [
            DocumentSummary(document_id=row.id, title=row.title, status=row.status.value)
            for row in rows
        ]


async def retitle_documents(
    dry_run: bool = False,
) -> list[tuple[uuid.UUID, str, str]]:
    """Derive clean titles for all ready documents using the LLM.

    Returns (doc_id, old_title, new_title) for every document whose title changed.
    When dry_run is True, computes changes but does not write them.
    """
    import asyncio

    from hermione.llm import derive_title

    async with async_session() as session:
        q = (
            select(Document.id, Document.title, Document.source_meta, Summary.content)
            .join(Summary, Summary.document_id == Document.id, isouter=True)
            .where(Document.status == DocumentStatus.ready)
            .order_by(Document.id)
        )
        rows = (await session.execute(q)).all()

    if not rows:
        return []

    # Only retitle documents that have summary content — nothing to derive from otherwise.
    eligible = [row for row in rows if row.content and row.content.strip()]
    if not eligible:
        return []

    async def _derive(row) -> str:
        hint = (row.source_meta or {}).get("filename") or (row.source_meta or {}).get("url") or row.title
        return await derive_title(row.content, hint=hint)

    new_titles = await asyncio.gather(*[_derive(row) for row in eligible])

    changes = [
        (row.id, row.title, new)
        for row, new in zip(eligible, new_titles)
        if row.title != new
    ]

    if dry_run or not changes:
        return changes

    async with async_session() as session:
        for doc_id, _, new_title in changes:
            doc = await session.get(Document, doc_id)
            if doc:
                doc.title = new_title
        await session.commit()

    return changes
