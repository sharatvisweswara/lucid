import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import delete as sa_delete
from sqlalchemy import or_, select, update
from sqlalchemy.orm import joinedload

from lucid.db import async_session
from lucid.models.knowledge import (
    Document,
    DocumentEntity,
    DocumentStatus,
    Source,
    Stream,
    StreamKind,
    StreamMode,
    Summary,
)
from lucid.summary_text import clean_summary_text
from lucid.title_text import decode_title_entities


@dataclass
class DocumentSummary:
    """Minimal document record for listing."""

    document_id: uuid.UUID
    title: str
    status: str

    def __post_init__(self) -> None:
        self.title = decode_title_entities(self.title)


@dataclass
class LibraryRow:
    """A document row for the library list view."""

    document_id: uuid.UUID
    title: str
    status: str
    content_type: str
    source_kind: str
    external_id: str | None
    created_at: datetime
    updated_at: datetime
    source_meta: dict = field(default_factory=dict)
    url: str | None = None
    stream_id: uuid.UUID | None = None
    stream_kind: str | None = None
    abstract: str | None = None
    summary: str | None = None
    error_message: str | None = None

    def __post_init__(self) -> None:
        self.title = decode_title_entities(self.title)
        self.abstract = clean_summary_text(self.abstract) if self.status == "ready" else None
        self.summary = clean_summary_text(self.summary) if self.status == "ready" else None


@dataclass
class DocumentDetail:
    """Full document record for the detail view."""

    document_id: uuid.UUID
    title: str
    status: str
    content_type: str
    abstract: str | None
    summary: str | None
    normalized_content: str | None
    error_message: str | None
    source_kind: str
    external_id: str | None
    created_at: datetime
    updated_at: datetime
    source_meta: dict = field(default_factory=dict)
    url: str | None = None
    processing_stage: str | None = None

    def __post_init__(self) -> None:
        self.title = decode_title_entities(self.title)
        self.abstract = clean_summary_text(self.abstract) if self.status == "ready" else None
        self.summary = clean_summary_text(self.summary) if self.status == "ready" else None


async def get_document_status(document_id: uuid.UUID) -> DocumentStatus | None:
    async with async_session() as session:
        return await session.scalar(select(Document.status).where(Document.id == document_id))


async def get_document(document_id: uuid.UUID) -> DocumentDetail | None:
    """Return a single document with its summary and source kind, or None."""
    async with async_session() as session:
        stmt = (
            select(Document)
            .options(joinedload(Document.summary), joinedload(Document.source))
            .where(Document.id == document_id)
        )
        doc = (await session.execute(stmt)).scalar_one_or_none()
        if doc is None:
            return None
        source_meta = dict(doc.source_meta or {})
        if doc.source.name == "plaid" and doc.stream_id and doc.external_id:
            from lucid.streams.plaid_categories import current_categories

            categories = await current_categories(session, doc)
            if categories:
                source_meta["plaid_transaction_categories"] = categories
        return DocumentDetail(
            document_id=doc.id,
            processing_stage="understanding"
            if doc.ingestion_understanding_run_id
            and doc.status in {DocumentStatus.processing, DocumentStatus.failed}
            else None,
            title=doc.title,
            status=doc.status.value,
            content_type=doc.content_type,
            abstract=doc.summary.abstract if doc.summary else None,
            summary=doc.summary.summary if doc.summary else None,
            normalized_content=doc.normalized_content,
            error_message=doc.error_message,
            source_kind=doc.source.name,
            external_id=doc.external_id,
            created_at=doc.created_at,
            updated_at=doc.updated_at,
            source_meta=source_meta,
            url=doc.url,
        )


LibrarySort = Literal["created_at", "updated_at", "source"]
LibraryOrder = Literal["asc", "desc"]


async def query_library(
    source_type: str | None = None,
    status: DocumentStatus | None = None,
    entity: int | None = None,
    stream_id: uuid.UUID | None = None,
    stream_kind: StreamKind | None = None,
    origin: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    limit: int = 50,
    sort: LibrarySort = "created_at",
    order: LibraryOrder = "desc",
    cursor_key: datetime | str | None = None,
    cursor_id: uuid.UUID | None = None,
    category: str | None = None,
) -> list[LibraryRow]:
    """Return a stably ordered library page filtered by the given criteria.

    ``entity`` is an entity ID. ``cursor_key`` and ``cursor_id`` form a
    composite keyset cursor. Document ID is always the deterministic secondary
    ordering key, so matching primary sort values do not skip or repeat rows.
    """
    sort_column = {
        "created_at": Document.created_at,
        "updated_at": Document.updated_at,
        "source": Source.name,
    }[sort]
    order_by = (
        (sort_column.asc(), Document.id.asc())
        if order == "asc"
        else (sort_column.desc(), Document.id.desc())
    )
    if entity is not None:
        from lucid.graph.service import resolve_entity_scope_id

        entity = await resolve_entity_scope_id(entity)
    async with async_session() as session:
        stmt = (
            select(Document, Source.name, Summary.abstract, Summary.summary, Stream.kind)
            .join(Source, Source.id == Document.source_id)
            .outerjoin(
                Summary, (Summary.document_id == Document.id) & Summary.is_current.is_(True)
            )
            .outerjoin(Stream, Stream.id == Document.stream_id)
            .order_by(*order_by)
            .limit(limit)
        )
        if category is not None:
            from lucid.understanding.corrections import category_condition

            stmt = stmt.where(category_condition(category))
        if source_type is not None:
            stmt = stmt.where(Source.name == source_type)
        if status is not None:
            stmt = stmt.where(Document.status == status)
        if created_from is not None:
            stmt = stmt.where(Document.created_at >= created_from)
        if created_to is not None:
            stmt = stmt.where(Document.created_at <= created_to)
        if cursor_key is not None and cursor_id is not None:
            if order == "asc":
                stmt = stmt.where(
                    or_(
                        sort_column > cursor_key,
                        (sort_column == cursor_key) & (Document.id > cursor_id),
                    )
                )
            else:
                stmt = stmt.where(
                    or_(
                        sort_column < cursor_key,
                        (sort_column == cursor_key) & (Document.id < cursor_id),
                    )
                )
        if stream_id is not None:
            stmt = stmt.where(Document.stream_id == stream_id)
        if stream_kind is not None:
            stmt = stmt.where(Stream.kind == stream_kind)
        if origin == "stream":
            stmt = stmt.where(Document.stream_id.is_not(None))
        elif origin == "manual":
            stmt = stmt.where(Document.stream_id.is_(None))
        if entity is not None:
            stmt = stmt.where(
                Document.id.in_(
                    select(DocumentEntity.document_id).where(DocumentEntity.entity_id == entity)
                )
            )
        rows = await session.execute(stmt)
        return [
            LibraryRow(
                document_id=doc.id,
                title=doc.title,
                status=doc.status.value,
                content_type=doc.content_type,
                source_kind=source_name,
                external_id=doc.external_id,
                created_at=doc.created_at,
                updated_at=doc.updated_at,
                source_meta=doc.source_meta or {},
                url=doc.url,
                stream_id=doc.stream_id,
                stream_kind=stream_kind.value if stream_kind is not None else None,
                abstract=abstract,
                summary=summary,
                error_message=doc.error_message,
            )
            for doc, source_name, abstract, summary, stream_kind in rows
        ]


async def delete_document(document_id: uuid.UUID) -> bool:
    """Delete a document and its derived rows. Returns False if it did not exist.

    Chunks, summaries, links, and document-entity rows are removed via their
    ON DELETE CASCADE foreign keys; ledger rows keep their audit trail with
    ``document_id`` set to NULL.
    """
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            return False
        from lucid.associations.cache import invalidate_answers

        await invalidate_answers(session, [document_id])
        await session.execute(sa_delete(Document).where(Document.id == document_id))
        await session.commit()
        return True


async def list_documents(
    limit: int = 50,
    status: DocumentStatus | None = None,
    source_type: str | None = None,
) -> list[DocumentSummary]:
    """Return documents ordered by ID, optionally filtered by status and/or source type."""
    async with async_session() as session:
        q = select(Document.id, Document.title, Document.status)
        if source_type is not None:
            q = q.join(Source, Source.id == Document.source_id).where(Source.name == source_type)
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

    from lucid.llm import derive_title

    async with async_session() as session:
        q = (
            select(
                Document.id,
                Document.title,
                Document.source_meta,
                Source.name.label("source_name"),
                Summary.abstract,
            )
            .join(Source, Source.id == Document.source_id)
            .join(
                Summary,
                (Summary.document_id == Document.id) & Summary.is_current.is_(True),
                isouter=True,
            )
            .where(Document.status == DocumentStatus.ready)
            .order_by(Document.id)
        )
        rows = (await session.execute(q)).all()

    if not rows:
        return []

    # Only retitle documents that have summary content — nothing to derive from otherwise.
    eligible = [row for row in rows if row.abstract and row.abstract.strip()]
    if not eligible:
        return []

    async def _derive(row) -> str:
        meta = row.source_meta or {}
        hint = meta.get("filename") or meta.get("url") or row.title
        from lucid.ingest.policy import document_context_is_restricted, is_restricted
        from lucid.pipeline_models import pipeline_scope

        with pipeline_scope(
            local_only=is_restricted(meta, row.source_name)
            or await document_context_is_restricted([row.id], require_clearance=False)
        ):
            return await derive_title(row.abstract, hint=hint)

    new_titles = await asyncio.gather(*[_derive(row) for row in eligible])

    changes = [
        (row.id, row.title, new)
        for row, new in zip(eligible, new_titles, strict=True)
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


async def archive_document(document_id: uuid.UUID) -> bool:
    """Set archived_at to now. Returns False if the document does not exist."""
    async with async_session() as session:
        result = await session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(archived_at=datetime.now(UTC), snoozed_until=None, resurfaced_at=None)
            .returning(Document.id)
        )
        await session.commit()
        return result.scalar_one_or_none() is not None


async def unarchive_document(document_id: uuid.UUID) -> bool:
    """Clear archived_at. Returns False if the document does not exist."""
    async with async_session() as session:
        result = await session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(archived_at=None)
            .returning(Document.id)
        )
        await session.commit()
        return result.scalar_one_or_none() is not None


class InboxTransitionError(Exception):
    """Raised when a requested inbox batch cannot be transitioned as a whole."""


class InboxDocumentNotFoundError(Exception):
    """Raised when an inbox action targets a document that does not exist."""


class SnoozeTimeError(ValueError):
    """Raised when a snooze time is not an aware future instant."""


class SnoozeChangedError(InboxTransitionError):
    """Raised when a conditional snooze mutation observes a newer schedule."""


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise SnoozeTimeError("snoozed_until must include a UTC offset")
    return value.astimezone(UTC)


async def snooze_inbox_document(
    document_id: uuid.UUID,
    *,
    until: datetime,
    expected_until: datetime | None,
    now: datetime | None = None,
) -> datetime:
    """Create or replace an active inbox document's schedule conditionally."""
    now_utc = _as_utc(now or datetime.now(UTC))
    until_utc = _as_utc(until)
    expected_utc = _as_utc(expected_until) if expected_until is not None else None
    if until_utc <= now_utc:
        raise SnoozeTimeError("snoozed_until must be in the future")

    async with async_session() as session, session.begin():
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            raise InboxDocumentNotFoundError(f"document {document_id} not found")
        stream = await session.get(Stream, doc.stream_id) if doc.stream_id is not None else None
        if stream is None or stream.mode != StreamMode.inbox or doc.archived_at is not None:
            raise InboxTransitionError("document is not an active inbox item")
        if doc.snoozed_until != expected_utc:
            raise SnoozeChangedError("snooze schedule changed; refresh and try again")
        doc.snoozed_until = until_utc
        doc.resurfaced_at = None
    return until_utc


async def cancel_inbox_snooze(
    document_id: uuid.UUID,
    *,
    expected_until: datetime,
    now: datetime | None = None,
) -> None:
    """Conditionally cancel an inbox document's schedule and resurface it."""
    now_utc = _as_utc(now or datetime.now(UTC))
    expected_utc = _as_utc(expected_until)
    async with async_session() as session, session.begin():
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            raise InboxDocumentNotFoundError(f"document {document_id} not found")
        stream = await session.get(Stream, doc.stream_id) if doc.stream_id is not None else None
        if stream is None or stream.mode != StreamMode.inbox or doc.archived_at is not None:
            raise InboxTransitionError("document is not an active inbox item")
        if doc.snoozed_until != expected_utc:
            raise SnoozeChangedError("snooze schedule changed; refresh and try again")
        doc.snoozed_until = None
        doc.resurfaced_at = now_utc


async def release_due_snoozes(now: datetime | None = None) -> int:
    """Release every due active Inbox schedule. Safe to run repeatedly."""
    now_utc = _as_utc(now or datetime.now(UTC))
    async with async_session() as session, session.begin():
        result = await session.execute(
            update(Document)
            .where(
                Document.snoozed_until.is_not(None),
                Document.snoozed_until <= now_utc,
                Document.archived_at.is_(None),
            )
            .values(snoozed_until=None, resurfaced_at=now_utc)
        )
        return result.rowcount or 0


async def transition_inbox_documents(
    document_ids: list[uuid.UUID], *, archived: bool
) -> list[uuid.UUID]:
    """Atomically archive or restore eligible inbox documents.

    Every requested document must belong to an inbox-mode stream and currently
    be in the source state for the requested transition.  The rows are locked
    while validating so a concurrent state change cannot produce a partial
    update.
    """
    unique_ids = list(dict.fromkeys(document_ids))
    source_state = (
        Document.archived_at.is_(None) if archived else Document.archived_at.is_not(None)
    )

    async with async_session() as session, session.begin():
        eligible_ids = set(
            (
                await session.execute(
                    select(Document.id)
                    .join(Stream, Document.stream_id == Stream.id)
                    .where(
                        Document.id.in_(unique_ids),
                        Stream.mode == StreamMode.inbox,
                        source_state,
                        Document.snoozed_until.is_(None) if archived else True,
                    )
                    .with_for_update()
                )
            ).scalars()
        )
        if len(eligible_ids) != len(unique_ids):
            raise InboxTransitionError("all documents must be eligible for this inbox transition")

        values: dict[str, datetime | None] = {
            "archived_at": datetime.now(UTC) if archived else None
        }
        if archived:
            values.update(snoozed_until=None, resurfaced_at=None)
        await session.execute(update(Document).where(Document.id.in_(unique_ids)).values(**values))

    return unique_ids


async def query_processing_queue(limit: int = 100) -> list[LibraryRow]:
    """Return pending, processing, and failed documents ordered by created_at desc."""
    active_statuses = [DocumentStatus.pending, DocumentStatus.processing, DocumentStatus.failed]
    async with async_session() as session:
        stmt = (
            select(Document, Source.name, Summary.abstract, Summary.summary)
            .join(Source, Source.id == Document.source_id)
            .outerjoin(
                Summary, (Summary.document_id == Document.id) & Summary.is_current.is_(True)
            )
            .where(Document.status.in_(active_statuses))
            .order_by(Document.created_at.desc(), Document.id.desc())
            .limit(limit)
        )
        rows = await session.execute(stmt)
        return [
            LibraryRow(
                document_id=doc.id,
                title=doc.title,
                status=doc.status.value,
                content_type=doc.content_type,
                source_kind=source_name,
                external_id=doc.external_id,
                created_at=doc.created_at,
                updated_at=doc.updated_at,
                source_meta=doc.source_meta or {},
                url=doc.url,
                abstract=abstract,
                summary=summary,
                error_message=doc.error_message,
            )
            for doc, source_name, abstract, summary in rows
        ]
