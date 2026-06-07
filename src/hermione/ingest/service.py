"""Ingest service — accepts content, creates documents, and runs the processing pipeline."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hermione.config import settings
from hermione.db import async_session
from hermione.embed import embed_texts
from hermione.ingest.acquire import AcquiredContent, acquire_file, acquire_note, acquire_url
from hermione.ingest.chunk import chunk_document, chunk_text
from hermione.ingest.normalize import normalize
from hermione.llm import derive_title, extract_entities, summarize
from hermione.models.knowledge import Chunk, Document, DocumentStatus, Source, Summary

log = logging.getLogger(__name__)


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


async def ingest_and_process(
    acquired: AcquiredContent,
    source_name: str,
    note_text: str | None = None,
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
            source_meta=acquired.meta,
            status=DocumentStatus.processing,
        )
        session.add(doc)
        await session.flush()
        doc_id = doc.id

        try:
            normalized = normalize(acquired.raw_bytes, acquired.content_type, note_text=note_text)
            if not normalized.markdown.strip():
                raise ValueError("normalization produced empty content")

            doc.normalized_content = normalized.markdown
            doc.canonical_json = normalized.canonical_json

            if normalized.canonical_json is not None:
                chunks = chunk_document(normalized.canonical_json)
            else:
                chunks = chunk_text(
                    normalized.markdown, size=settings.chunk_size, overlap=settings.chunk_overlap
                )
            log.info("document %s: %d chunks", doc_id, len(chunks))

            texts = [c.text for c in chunks]
            embeddings = await embed_texts(texts)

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

            if acquired.content_type == "text/x-note" and len(normalized.markdown) <= settings.chunk_size:
                summary_text = normalized.markdown
            else:
                summary_text = await summarize(normalized.markdown, title=acquired.title)
            session.add(Summary(document_id=doc_id, content=summary_text))

            if acquired.content_type != "text/x-note":
                if normalized.extracted_title:
                    doc.title = normalized.extracted_title
                else:
                    doc.title = await derive_title(summary_text, hint=acquired.title)
                log.debug("document %s title: %r", doc_id, doc.title)

            doc.status = DocumentStatus.ready
            log.info("document %s processed successfully", doc_id)

        except Exception:
            doc.status = DocumentStatus.failed
            import traceback

            doc.error_message = traceback.format_exc()
            log.exception("failed to process document %s", doc_id)

        # Entity extraction is non-fatal: failures leave the document in ready status.
        if doc.status == DocumentStatus.ready:
            try:
                from hermione.graph.service import compute_document_links, upsert_entities

                entities = await extract_entities(
                    doc.normalized_content or "", title=doc.title
                )
                if entities:
                    await upsert_entities(session, doc_id, entities)
                    links_created = await compute_document_links(session, doc_id)
                    log.info(
                        "document %s: %d entities, %d new links",
                        doc_id,
                        len(entities),
                        links_created,
                    )
            except Exception:
                log.exception("entity extraction failed for document %s (non-fatal)", doc_id)

        final_status = doc.status
        await session.commit()

    return doc_id, final_status


class IngestResult:
    """Result of an ingestion operation."""

    def __init__(self, doc_id: uuid.UUID, status: DocumentStatus):
        self.doc_id = doc_id
        self.status = status

    @property
    def failed(self) -> bool:
        """Whether processing failed."""
        return self.status == DocumentStatus.failed


async def ingest_url(url: str) -> IngestResult:
    """Ingest a URL into the knowledge base."""
    acquired = await acquire_url(url)
    doc_id, status = await ingest_and_process(acquired, source_name="url")
    return IngestResult(doc_id, status)


async def ingest_file(path: str) -> IngestResult:
    """Ingest a local file into the knowledge base."""
    acquired = acquire_file(path)
    doc_id, status = await ingest_and_process(acquired, source_name="file")
    return IngestResult(doc_id, status)


async def ingest_note(text: str, title: str | None = None) -> IngestResult:
    """Ingest a short note into the knowledge base."""
    acquired = acquire_note(text, title=title)
    doc_id, status = await ingest_and_process(acquired, source_name="note", note_text=text)
    return IngestResult(doc_id, status)
