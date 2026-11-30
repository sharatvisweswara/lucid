"""Ingest service — accepts content, creates documents, and runs the processing pipeline."""

import enum
import hashlib
import logging
import mimetypes
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from lucid.activity.recording import current, observe, outcome, processing, stage
from lucid.config import settings
from lucid.db import async_session
from lucid.embed import embed_texts
from lucid.ingest.acquire import AcquiredContent, acquire_file, acquire_note, acquire_url
from lucid.ingest.chunk import chunk_document, chunk_text
from lucid.ingest.normalize import clean_email_markdown_noise, normalize, normalize_email_html
from lucid.llm import clean_email_markdown
from lucid.models.knowledge import (
    Chunk,
    Document,
    DocumentStatus,
    EvidenceVersion,
    Link,
    Source,
    Summary,
)
from lucid.understanding.evidence import SourceEnvelope, build_envelope

log = logging.getLogger(__name__)


def _url_from_meta(meta: dict) -> str | None:
    """Return the first URL-like value from known meta keys, or None.

    Checks keys ``url``, ``original_link``, and ``link`` in that order.
    Returns None if the result doesn't start with ``http://`` or ``https://``.
    """
    raw = meta.get("url") or meta.get("original_link") or meta.get("link")
    if not raw:
        return None
    value = str(raw).strip()
    if value.startswith("http://") or value.startswith("https://"):
        return value
    return None


def compute_content_hash(*, title: str, body: str, state: str) -> str:
    """Return a deterministic SHA-256 hex digest over meaningful content fields.

    The hash covers stripped title, body, and state so that cosmetic metadata
    (labels, assignees) do not trigger reprocessing.
    """
    payload = f"{title.strip()}\n{body.strip()}\n{state.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _should_clean_email(acquired: AcquiredContent, source_name: str = "") -> bool:
    return "email_body_source" in acquired.meta


async def update_document_source_meta(
    document_id: uuid.UUID,
    source_meta: dict,
    *,
    acquired: AcquiredContent | None = None,
) -> None:
    """Perform a metadata-only update on a document.

    Update source fields without re-embedding unchanged body text. A new source
    snapshot invalidates understanding even if display markdown is unchanged.
    """
    reindex = False
    async with async_session() as session, session.begin():
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None or doc.error_message == "superseded_source_capture":
            return
        doc.source_meta = source_meta
        doc.updated_at = func.greatest(
            func.clock_timestamp(), doc.updated_at + timedelta(microseconds=1)
        )
        if acquired is not None:
            if not doc.indexed_for_understanding:
                reindex = True
            else:
                previous_generation = doc.evidence_generation
                source_name = await session.scalar(
                    select(Source.name).where(Source.id == doc.source_id)
                )
                normalized = normalize(acquired.raw_bytes, acquired.content_type)
                await _capture_evidence(session, doc, acquired, normalized, source_name or "")
                if previous_generation != doc.evidence_generation:
                    from sqlalchemy import delete

                    from lucid.understanding.service import queue_understanding

                    await session.execute(delete(Summary).where(Summary.document_id == doc.id))
                    await queue_understanding(session, doc.id, retry=True, ingestion=True)
    if reindex:
        # An interrupted capture has no confirmed index to reuse.
        from dataclasses import replace

        await reprocess_document_from_stream(document_id, replace(acquired, meta=source_meta))
        return
    observe("metadata_updated")
    log.info("document %s: metadata-only update", document_id)


async def _capture_evidence(session, doc, acquired, normalized, source_name) -> SourceEnvelope:
    envelope = build_envelope(acquired, normalized, source=source_name)
    return await store_evidence(session, doc, envelope)


async def store_evidence(session, doc, envelope: SourceEnvelope) -> SourceEnvelope:
    """Persist a prepared snapshot in the caller's short transaction."""
    await session.execute(
        insert(EvidenceVersion)
        .values(
            id=uuid.uuid4(),
            document_id=doc.id,
            generation=envelope.generation,
            payload=envelope.to_dict(),
        )
        .on_conflict_do_nothing(index_elements=["document_id", "generation"])
    )
    if doc.evidence_generation and doc.evidence_generation != envelope.generation:
        from lucid.understanding.corrections import invalidate_source

        await invalidate_source(session, doc)
    doc.evidence_generation = envelope.generation
    return envelope


async def _get_or_create_source(session: AsyncSession, name: str) -> int:
    """Get or create a source by name, returning its id."""
    result = await session.execute(select(Source).where(Source.name == name))
    source = result.scalar_one_or_none()
    if source:
        return source.id
    source = Source(name=name)
    session.add(source)
    await session.flush()
    return source.id


async def _run_pipeline(
    session: AsyncSession,
    doc: Document,
    acquired: AcquiredContent,
    note_text: str | None,
    source_name: str = "",
) -> None:
    from lucid.ingest.policy import document_context_is_restricted, is_restricted
    from lucid.pipeline_models import pipeline_scope

    with pipeline_scope(
        new_source=True,
        local_only=is_restricted(acquired.meta, source_name)
        or is_restricted(doc.source_meta)
        or "finance" in acquired.declared_classes
        or await document_context_is_restricted(
            [doc.id], session=session, require_clearance=False
        ),
    ):
        await _process_document(session, doc, acquired, note_text, source_name)


async def _process_document(
    session: AsyncSession,
    doc: Document,
    acquired: AcquiredContent,
    note_text: str | None,
    source_name: str = "",
) -> None:
    """Run the processing pipeline against an already-persisted document row.

    Index the source, then hand the current evidence to the mandatory Understanding
    worker. Only its fenced publication can make this document ready.
    """
    doc_id = doc.id
    generation = doc.evidence_generation
    doc.ingestion_understanding_run_id = None
    doc.status = DocumentStatus.processing
    await session.commit()
    run = current.get()
    if run:
        run.document_id = str(doc_id)
        run.document_title = doc.title
        run.source_name = run.source_name or source_name or None
        if "acquire" not in run.completed_stages:
            run.completed_stages.add("acquire")
            await run.emit("succeeded", "acquire")

    try:
        from lucid.ingest.policy import require_processing_policy

        require_processing_policy(acquired.meta)
        async with stage("normalize"):
            is_email = _should_clean_email(acquired, source_name)
            if is_email and acquired.content_type in (
                "text/html",
                "application/xhtml+xml",
            ):
                normalized = normalize_email_html(acquired.raw_bytes)
            else:
                normalized = normalize(
                    acquired.raw_bytes, acquired.content_type, note_text=note_text
                )
            if not normalized.markdown.strip() and not acquired.structured:
                raise ValueError("normalization produced empty content")
            envelope = await _capture_evidence(session, doc, acquired, normalized, source_name)
            from lucid.pipeline_models import set_source_input

            set_source_input(envelope.analysis_text)
            generation = envelope.generation
            await session.commit()
            if not normalized.markdown.strip():
                import json

                normalized.markdown = json.dumps(acquired.structured, ensure_ascii=False)
        if is_email:
            normalized.markdown = clean_email_markdown_noise(normalized.markdown)
            try:
                async with stage("email_cleanup"):
                    cleaned = await clean_email_markdown(normalized.markdown, title=acquired.title)
                    if cleaned.strip():
                        normalized.markdown = clean_email_markdown_noise(cleaned)
            except Exception:
                log.warning(
                    "document %s: email cleanup failed; using raw markdown",
                    doc_id,
                    exc_info=True,
                )

        async with stage("chunk"):
            if normalized.canonical_json is not None:
                chunks = chunk_document(normalized.canonical_json)
            else:
                chunks = chunk_text(
                    normalized.markdown, size=settings.chunk_size, overlap=settings.chunk_overlap
                )
            log.info("document %s: %d chunks", doc_id, len(chunks))

        observe("chunks", len(chunks))
        texts = [c.text for c in chunks]
        async with stage("embed"):
            embeddings = await embed_texts(texts)
        observe("embeddings", len(embeddings))

        await session.refresh(doc, with_for_update=True)
        if (
            doc.evidence_generation != generation
            or doc.status != DocumentStatus.processing
            or doc.ingestion_understanding_run_id is not None
        ):
            return
        doc.normalized_content = normalized.markdown
        doc.canonical_json = normalized.canonical_json
        for i, (chunk, emb) in enumerate(zip(chunks, embeddings, strict=True)):
            session.add(
                Chunk(
                    document_id=doc_id,
                    position=i,
                    content=chunk.text,
                    embedding=emb,
                    section_path=chunk.section_path,
                    chunk_type=chunk.chunk_type,
                    page=chunk.page,
                    meta=chunk.meta,
                )
            )

        async with stage("title"):
            if (
                acquired.content_type != "text/x-note"
                and not (acquired.meta.get("rss_entry_title") or "").strip()
                and normalized.extracted_title
            ):
                doc.title = normalized.extracted_title
        if run:
            run.document_title = doc.title
        try:
            from lucid.graph.service import extract_cross_source_links

            async with stage("references"):
                references_created = await extract_cross_source_links(
                    session,
                    doc_id,
                    doc.normalized_content or "",
                )
            observe("references", references_created)
            if references_created:
                log.info(
                    "document %s: %d cross-source reference links",
                    doc_id,
                    references_created,
                )
        except Exception:
            log.exception("cross-source link extraction failed for document %s", doc_id)
        from lucid.understanding.service import queue_understanding

        await queue_understanding(session, doc_id, retry=True, ingestion=True)
    except Exception:
        log.exception("document %s: ingestion failed", doc_id)
        await session.rollback()
        await session.refresh(doc, with_for_update=True)
        if (
            doc.evidence_generation == generation
            and doc.status == DocumentStatus.processing
            and doc.ingestion_understanding_run_id is None
        ):
            doc.status = DocumentStatus.failed
            doc.error_message = "Ingestion could not finish indexing or queueing Understanding."


async def _clear_document_derivatives(session: AsyncSession, document_id: uuid.UUID) -> None:
    """Remove derived rows for a document before reprocessing it."""
    from sqlalchemy import and_, or_
    from sqlalchemy import delete as sa_delete

    from lucid.graph.service import (
        delete_orphan_entities,
        document_entity_impact_set,
        reconcile_document_links,
    )
    from lucid.models.knowledge import DocumentEntity, Link

    pre_entity_document_ids = await document_entity_impact_set(session, document_id)
    prior_entities = list(
        await session.scalars(
            select(DocumentEntity.entity_id).where(DocumentEntity.document_id == document_id)
        )
    )
    await session.execute(sa_delete(Chunk).where(Chunk.document_id == document_id))
    await session.execute(sa_delete(Summary).where(Summary.document_id == document_id))
    await session.execute(
        sa_delete(DocumentEntity).where(DocumentEntity.document_id == document_id)
    )
    await session.execute(
        sa_delete(Link).where(
            or_(
                Link.from_document_id == document_id,
                and_(
                    Link.to_document_id == document_id,
                    Link.link_type != "references",
                ),
            )
        )
    )
    await delete_orphan_entities(session, candidates=prior_entities)
    await reconcile_document_links(session, pre_entity_document_ids)


def _capture_outcome(status: DocumentStatus) -> None:
    outcome(
        failed=status == DocumentStatus.failed,
        message_key="awaiting_understanding" if status == DocumentStatus.processing else None,
    )


@processing
async def ingest_and_process(
    acquired: AcquiredContent,
    source_name: str,
    note_text: str | None = None,
    *,
    stream_identity: tuple[uuid.UUID, str] | None = None,
) -> tuple[uuid.UUID, DocumentStatus]:
    """Create a document from acquired content and run the full processing pipeline.

    Returns (document_id, final_status).
    """
    async with async_session() as session:
        source_id = await _get_or_create_source(session, source_name)

        doc = Document(
            title=acquired.title,
            content_type=acquired.content_type,
            raw_content=acquired.raw_bytes or None,
            source_id=source_id,
            stream_id=stream_identity[0] if stream_identity else None,
            external_id=stream_identity[1] if stream_identity else None,
            source_meta=acquired.meta,
            url=_url_from_meta(acquired.meta),
            status=DocumentStatus.processing,
        )
        session.add(doc)
        await session.flush()
        doc_id = doc.id

        await _run_pipeline(session, doc, acquired, note_text, source_name=source_name)

        final_status = doc.status
        await session.commit()
        _capture_outcome(final_status)

    return doc_id, final_status


@processing
async def reprocess_document_from_stream(
    document_id: uuid.UUID,
    acquired: AcquiredContent,
) -> tuple[uuid.UUID, DocumentStatus] | None:
    """Re-run the processing pipeline for an existing stream document in place.

    Clears the document's derived rows (chunks, summary, entity links, document
    links) and re-runs the pipeline against the provided *new* ``AcquiredContent``.
    This is the upsert path for mutable stream items: the same document id is
    kept, but its content is replaced.

    Returns (document_id, final_status), or None if the document does not exist.
    """
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            outcome(skipped=True, message_key="document_missing")
            return None

        if doc.error_message == "superseded_source_capture":
            outcome(skipped=True)
            return None
        await _clear_document_derivatives(session, document_id)

        note_text = (
            acquired.raw_bytes.decode("utf-8", errors="replace")
            if acquired.content_type == "text/x-note"
            else None
        )

        doc.status = DocumentStatus.processing
        doc.error_message = None
        doc.raw_content = acquired.raw_bytes or None
        doc.source_meta = acquired.meta
        doc.url = _url_from_meta(acquired.meta)
        doc.content_type = acquired.content_type
        doc.title = acquired.title
        doc.updated_at = func.greatest(
            func.clock_timestamp(), doc.updated_at + timedelta(microseconds=1)
        )

        await _run_pipeline(
            session,
            doc,
            acquired,
            note_text,
            source_name=await session.scalar(select(Source.name).where(Source.id == doc.source_id))
            or "",
        )

        final_status = doc.status
        await session.commit()
        _capture_outcome(final_status)

    return document_id, final_status


@processing
async def reprocess_document(
    document_id: uuid.UUID,
    *,
    pending_only: bool = False,
) -> tuple[uuid.UUID, DocumentStatus] | None:
    """Re-run the processing pipeline for an existing document in place.

    Clears the document's derived rows (chunks, summary, entity links, document
    links) and re-runs the pipeline against its stored raw content. Returns
    (document_id, final_status), or None if the document does not exist.
    """
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            outcome(skipped=True, message_key="document_missing")
            return None

        if doc.error_message == "superseded_source_capture":
            outcome(skipped=True)
            return None
        if pending_only and (
            doc.status not in {DocumentStatus.pending, DocumentStatus.processing}
            or doc.ingestion_understanding_run_id is not None
        ):
            outcome(skipped=True)
            return document_id, doc.status
        await _clear_document_derivatives(session, document_id)

        evidence = await session.scalar(
            select(EvidenceVersion).where(
                EvidenceVersion.document_id == doc.id,
                EvidenceVersion.generation == doc.evidence_generation,
            )
        )
        envelope = SourceEnvelope.from_dict(evidence.payload) if evidence else None
        note_text = (
            (doc.raw_content or b"").decode("utf-8") if doc.content_type == "text/x-note" else None
        )
        acquired = AcquiredContent(
            raw_bytes=doc.raw_content or b"",
            content_type=doc.content_type,
            title=envelope.title if envelope else doc.title,
            meta=doc.source_meta or {},
            structured=envelope.structured if envelope else {},
            text_parts=envelope.parts if envelope else None,
            declared_classes=envelope.declared_classes if envelope else (),
            assertions=envelope.assertions if envelope else {},
            coverage=envelope.coverage if envelope else {},
        )

        doc.status = DocumentStatus.processing
        doc.error_message = None
        doc.url = _url_from_meta(doc.source_meta or {})

        await _run_pipeline(
            session,
            doc,
            acquired,
            note_text,
            source_name=envelope.source if envelope else "",
        )

        final_status = doc.status
        await session.commit()
        _capture_outcome(final_status)

    return document_id, final_status


class IngestResult:
    """Result of an ingestion operation."""

    def __init__(
        self,
        doc_id: uuid.UUID,
        status: DocumentStatus,
        attachment_ids: list[uuid.UUID] | None = None,
    ):
        self.doc_id = doc_id
        self.status = status
        self.attachment_ids = attachment_ids or []

    @property
    def failed(self) -> bool:
        """Whether processing failed."""
        return self.status == DocumentStatus.failed


@processing
async def ingest_eml_file(path: str) -> IngestResult:
    """Ingest a local RFC822/EML email file using the email processing pipeline."""
    from lucid.ingest.streams.imap import acquire_email_message

    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")
    raw_rfc822 = p.read_bytes()

    acquired = await acquire_email_message(
        raw_rfc822=raw_rfc822,
        stream_id=uuid.UUID(int=0),
        uid=0,
        uidvalidity=0,
    )
    acquired.meta["filename"] = p.name
    acquired.meta["path"] = str(p)
    acquired.meta["eml_import"] = True

    doc_id, status = await ingest_and_process(acquired, source_name="email")
    attachment_ids = await ingest_email_attachments(
        raw_rfc822,
        parent_document_id=doc_id,
        parent_meta=acquired.meta,
    )
    return IngestResult(doc_id, status, attachment_ids=attachment_ids)


async def ingest_email_attachments(
    raw_rfc822: bytes,
    *,
    parent_document_id: uuid.UUID,
    parent_meta: dict,
    source_name: str = "email",
) -> list[uuid.UUID]:
    """Ingest qualifying email attachments as documents linked to the parent email."""
    import email as _email

    from lucid.config import settings
    from lucid.ingest.streams.imap import extract_attachments

    msg = _email.message_from_bytes(raw_rfc822)
    max_bytes = settings.imap_max_attachment_size_mb * 1024 * 1024
    attachments = extract_attachments(msg, max_bytes=max_bytes)
    attachment_ids: list[uuid.UUID] = []

    for index, (data, filename, mime_type) in enumerate(attachments):
        attachment_meta = {
            "filename": filename,
            "email_attachment": True,
            "attachment_index": index,
            "parent_email_document_id": str(parent_document_id),
        }
        for key in ("external_id", "subject", "from", "date", "path"):
            if parent_meta.get(key):
                attachment_meta[f"parent_email_{key}"] = parent_meta[key]

        acquired = AcquiredContent(
            raw_bytes=data,
            content_type=mime_type,
            title=Path(filename).stem or filename,
            meta=attachment_meta,
            structured={"filename": filename, "parent_document_id": str(parent_document_id)},
            coverage={"file": "acquired_attachment"},
        )
        attachment_id, _status = await ingest_and_process(acquired, source_name=source_name)
        await _link_email_attachment(parent_document_id, attachment_id, filename)
        attachment_ids.append(attachment_id)

    return attachment_ids


async def _link_email_attachment(
    parent_document_id: uuid.UUID,
    attachment_document_id: uuid.UUID,
    filename: str,
) -> None:
    async with async_session() as session:
        existing = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == parent_document_id,
                    Link.to_document_id == attachment_document_id,
                    Link.link_type == "attachment",
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                Link(
                    from_document_id=parent_document_id,
                    to_document_id=attachment_document_id,
                    link_type="attachment",
                    score=1.0,
                    evidence=f"Email attachment: {filename}",
                )
            )
            await session.commit()


@processing
async def ingest_url(url: str) -> IngestResult:
    """Ingest a URL into the knowledge base."""
    async with stage("acquire"):
        acquired = await acquire_url(url)
    doc_id, status = await ingest_and_process(acquired, source_name="url")
    return IngestResult(doc_id, status)


@processing
async def ingest_file(path: str) -> IngestResult:
    """Ingest a local file into the knowledge base."""
    async with stage("acquire"):
        acquired = acquire_file(path)
    doc_id, status = await ingest_and_process(acquired, source_name="file")
    return IngestResult(doc_id, status)


@processing
async def ingest_note(text: str, title: str | None = None) -> IngestResult:
    """Ingest a short note into the knowledge base."""
    async with stage("acquire"):
        acquired = acquire_note(text, title=title)
    doc_id, status = await ingest_and_process(acquired, source_name="note", note_text=text)
    return IngestResult(doc_id, status)


_FILE_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".html": "text/html",
    ".htm": "text/html",
    ".eml": "message/rfc822",
}


def _content_type_from_filename(filename: str) -> str:
    """Determine content type from a filename's extension."""
    ext = Path(filename).suffix.lower()
    if ext in _FILE_CONTENT_TYPES:
        return _FILE_CONTENT_TYPES[ext]
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def _is_eml_upload(content_type: str, meta: dict) -> bool:
    filename = str(meta.get("filename") or "")
    return Path(filename).suffix.lower() == ".eml" or content_type.lower() == "message/rfc822"


async def _acquire_eml_upload(raw_rfc822: bytes, pending_meta: dict) -> AcquiredContent:
    from lucid.ingest.streams.imap import acquire_email_message

    acquired = await acquire_email_message(
        raw_rfc822=raw_rfc822,
        stream_id=uuid.UUID(int=0),
        uid=0,
        uidvalidity=0,
    )
    meta = dict(acquired.meta)
    for key in ("filename", "path"):
        if pending_meta.get(key):
            meta[key] = pending_meta[key]
    meta["eml_import"] = True
    acquired.meta = meta
    return acquired


async def create_pending_url_document(url: str) -> uuid.UUID:
    """Create a pending document for a URL and return its ID.

    The URL is stored in source_meta so the background worker can fetch it.
    """
    async with async_session() as session:
        source_id = await _get_or_create_source(session, "url")
        title = url.rsplit("/", 1)[-1] or url
        doc = Document(
            title=title,
            content_type="text/html",
            source_id=source_id,
            source_meta={"url": url},
            url=url,
            status=DocumentStatus.pending,
        )
        session.add(doc)
        await session.flush()
        doc_id = doc.id
        await session.commit()
    log.info("created pending url document %s for %s", doc_id, url)
    return doc_id


async def create_pending_file_document(
    raw_bytes: bytes,
    filename: str,
) -> uuid.UUID:
    """Create a pending document from raw file bytes and return its ID."""
    content_type = _content_type_from_filename(filename)
    source_name = "email" if _is_eml_upload(content_type, {"filename": filename}) else "file"
    source_meta = {"filename": filename}
    if source_name == "email":
        source_meta["eml_import"] = True
    async with async_session() as session:
        source_id = await _get_or_create_source(session, source_name)
        doc = Document(
            title=Path(filename).stem,
            content_type=content_type,
            raw_content=raw_bytes,
            source_id=source_id,
            source_meta=source_meta,
            status=DocumentStatus.pending,
        )
        session.add(doc)
        await session.flush()
        doc_id = doc.id
        await session.commit()
    log.info("created pending file document %s for %s", doc_id, filename)
    return doc_id


class ReprocessEligibility(enum.Enum):
    """Outcome of a reprocess request for an existing document.

    - ``ok``: the document was failed and has been reset to pending.
    - ``not_found``: no document with that id exists.
    - ``not_failed``: the document exists but is not in ``failed`` status.
    """

    ok = "ok"
    retry_understanding = "retry_understanding"
    superseded_source_capture = "superseded_source_capture"
    not_found = "not_found"
    not_failed = "not_failed"


async def mark_document_pending(document_id: uuid.UUID) -> bool:
    """Set a document's status to pending, clearing any prior error.

    Returns False if the document does not exist.
    """
    async with async_session() as session:
        result = await session.execute(
            update(Document)
            .where(
                Document.id == document_id,
                Document.error_message.is_distinct_from("superseded_source_capture"),
            )
            .values(
                status=DocumentStatus.pending,
                error_message=None,
                ingestion_understanding_run_id=None,
            )
            .returning(Document.id)
        )
        await session.commit()
        return result.scalar_one_or_none() is not None


async def mark_failed_document_pending(
    document_id: uuid.UUID,
) -> ReprocessEligibility:
    """Reset a ``failed`` document to ``pending`` so it can be reprocessed.

    Only documents currently in ``failed`` status are eligible. Clears
    ``error_message`` on success. Returns :class:`ReprocessEligibility`
    so the caller can distinguish missing documents from ineligible ones.
    """
    async with async_session() as session, session.begin():
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            return ReprocessEligibility.not_found
        if doc.error_message == "superseded_source_capture":
            return ReprocessEligibility.superseded_source_capture
        if doc.status != DocumentStatus.failed:
            return ReprocessEligibility.not_failed
        if doc.ingestion_understanding_run_id is not None:
            return ReprocessEligibility.retry_understanding
        doc.status = DocumentStatus.pending
        doc.error_message = None
        return ReprocessEligibility.ok


@processing
async def process_url_document(document_id: uuid.UUID) -> None:
    """Fetch the URL stored in a pending document and run the full pipeline.

    Reads the URL from source_meta, fetches it, updates raw_content and
    content_type, then runs normalize/chunk/embed/summarize/entities.
    """
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            log.warning("process_url_document: document %s not found", document_id)
            outcome(skipped=True, message_key="document_missing")
            return
        if (
            doc.status not in {DocumentStatus.pending, DocumentStatus.processing}
            or doc.indexed_for_understanding
        ):
            outcome(skipped=True)
            return
        url = (doc.source_meta or {}).get("url")
        if not url:
            doc.status = DocumentStatus.failed
            doc.error_message = "missing url in source_meta"
            await session.commit()
            outcome(failed=True)
            return
        doc.status = DocumentStatus.processing
        doc.error_message = None
        await session.commit()

    try:
        async with stage("acquire"):
            acquired = await acquire_url(url)
    except Exception:
        async with async_session() as session, session.begin():
            doc = await session.get(Document, document_id, with_for_update=True)
            if (
                doc
                and doc.status == DocumentStatus.processing
                and not doc.indexed_for_understanding
            ):
                doc.status = DocumentStatus.failed
                doc.error_message = "Could not fetch this URL. Retry the document."
        raise RuntimeError("URL capture failed.") from None

    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            outcome(skipped=True, message_key="document_missing")
            return
        if doc.status != DocumentStatus.processing or doc.indexed_for_understanding:
            outcome(skipped=True)
            return
        doc.raw_content = acquired.raw_bytes or None
        doc.content_type = acquired.content_type
        doc.title = acquired.title
        doc.url = _url_from_meta(acquired.meta)
        await _run_pipeline(session, doc, acquired, None, source_name="url")
        await session.commit()
        _capture_outcome(doc.status)


@processing
async def process_file_document(document_id: uuid.UUID) -> None:
    """Run the pipeline on a pending document using its stored raw_content."""
    attachment_payload: tuple[bytes, dict] | None = None
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            log.warning("process_file_document: document %s not found", document_id)
            outcome(skipped=True, message_key="document_missing")
            return
        if (
            doc.status not in {DocumentStatus.pending, DocumentStatus.processing}
            or doc.indexed_for_understanding
        ):
            outcome(skipped=True)
            return
        raw_bytes = doc.raw_content or b""
        pending_meta = doc.source_meta or {}
        if _is_eml_upload(doc.content_type, pending_meta):
            try:
                acquired = await _acquire_eml_upload(raw_bytes, pending_meta)
            except Exception:
                doc.status = DocumentStatus.failed
                doc.error_message = "Could not read this email. Retry the document."
                await session.commit()
                raise RuntimeError("Email capture failed.") from None
            doc.source_id = await _get_or_create_source(session, "email")
            doc.raw_content = acquired.raw_bytes or None
            doc.content_type = acquired.content_type
            doc.title = acquired.title
            doc.source_meta = acquired.meta
            doc.url = _url_from_meta(acquired.meta)
            source_name = "email"
            attachment_payload = (raw_bytes, acquired.meta)
        else:
            acquired = AcquiredContent(
                raw_bytes=raw_bytes,
                content_type=doc.content_type,
                title=doc.title,
                meta=pending_meta,
                structured={"filename": pending_meta.get("filename")},
                coverage={"file": "acquired"},
            )
            source_name = "file"
        doc.status = DocumentStatus.processing
        doc.error_message = None
        await _run_pipeline(session, doc, acquired, None, source_name=source_name)
        await session.commit()
        _capture_outcome(doc.status)

    if attachment_payload is not None:
        raw_rfc822, parent_meta = attachment_payload
        await ingest_email_attachments(
            raw_rfc822,
            parent_document_id=document_id,
            parent_meta=parent_meta,
        )
