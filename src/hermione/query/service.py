"""Query service — hybrid retrieval with vector search, full-text search, and RRF reranking."""

import logging
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from hermione.db import async_session
from hermione.embed import embed_query
from hermione.models.knowledge import Chunk, Document, DocumentStatus, Summary

log = logging.getLogger(__name__)

_RRF_K = 60


@dataclass
class SearchResult:
    """A document-level search result."""

    document_id: uuid.UUID
    title: str
    score: float
    best_chunk: str
    summary: str = ""
    source_meta: dict = field(default_factory=dict)


@dataclass
class ChunkResult:
    """A chunk-level search result for RAG contexts."""

    chunk_id: int
    document_id: uuid.UUID
    title: str
    content: str
    score: float
    source_meta: dict = field(default_factory=dict)
    section_path: str | None = None
    chunk_type: str | None = None
    page: int | None = None


async def search(
    query: str,
    limit: int = 10,
    source_type: str | None = None,
    expand: bool = True,
) -> list[SearchResult]:
    """Search for documents. Returns one result per document, deduplicated.

    When expand is True, documents related to the top results via entity
    links are appended at the end (score capped at 0.4) up to the limit.
    """
    ranked_chunks = await _ranked_chunks(query, limit * 3, source_type)

    # keep best chunk per document
    seen: dict[uuid.UUID, tuple[int, float, str]] = {}
    for chunk_id, doc_id, content, score, *_ in ranked_chunks:
        if doc_id not in seen or score > seen[doc_id][1]:
            seen[doc_id] = (chunk_id, score, content)

    doc_scores = sorted(seen.items(), key=lambda kv: kv[1][1], reverse=True)[:limit]

    results: list[SearchResult] = []
    async with async_session() as session:
        for doc_id, (_, score, best_chunk) in doc_scores:
            doc = await session.execute(
                select(Document).options(joinedload(Document.summary)).where(Document.id == doc_id)
            )
            doc = doc.scalar_one()
            results.append(
                SearchResult(
                    document_id=doc.id,
                    title=doc.title,
                    score=score,
                    best_chunk=best_chunk,
                    summary=(doc.summary.summary or doc.summary.abstract or "") if doc.summary else "",
                    source_meta=doc.source_meta or {},
                )
            )

    if expand and results and len(results) < limit:
        results = await _expand_with_related(results, limit)

    return results


async def _expand_with_related(
    results: list[SearchResult],
    limit: int,
) -> list[SearchResult]:
    """Append entity-linked documents not already in results."""
    from hermione.graph.service import get_related_document_ids

    existing_ids = {r.document_id for r in results}
    top_ids = [r.document_id for r in results[: min(5, len(results))]]
    related = await get_related_document_ids(top_ids, exclude_ids=existing_ids)
    if not related:
        return results

    slots = limit - len(results)
    to_add = related[:slots]

    async with async_session() as session:
        for doc_id, link_score in to_add:
            row = await session.execute(
                select(Document).options(joinedload(Document.summary)).where(Document.id == doc_id)
            )
            doc = row.scalar_one_or_none()
            if doc is None:
                continue
            # Cap related-doc scores below direct results
            adjusted_score = min(link_score * 0.4, 0.4)
            results.append(
                SearchResult(
                    document_id=doc.id,
                    title=doc.title,
                    score=adjusted_score,
                    best_chunk="",
                    summary=(doc.summary.summary or doc.summary.abstract or "") if doc.summary else "",
                    source_meta=doc.source_meta or {},
                )
            )
    return results


async def search_chunks(
    query: str,
    limit: int = 20,
    source_type: str | None = None,
) -> list[ChunkResult]:
    """Search for individual chunks. Intended for RAG retrieval."""
    ranked = await _ranked_chunks(query, limit, source_type)

    if not ranked:
        return []

    results: list[ChunkResult] = []
    async with async_session() as session:
        for chunk_id, doc_id, content, score, section_path, chunk_type, page in ranked:
            doc = await session.execute(select(Document).where(Document.id == doc_id))
            doc = doc.scalar_one()
            results.append(
                ChunkResult(
                    chunk_id=chunk_id,
                    document_id=doc_id,
                    title=doc.title,
                    content=content,
                    score=score,
                    source_meta=doc.source_meta or {},
                    section_path=section_path,
                    chunk_type=chunk_type,
                    page=page,
                )
            )

    return results


@dataclass
class DocumentSource:
    """A document-level source backing a generated answer."""

    document_id: uuid.UUID
    title: str
    summary: str
    source_meta: dict = field(default_factory=dict)


@dataclass
class AnswerResult:
    """An LLM-generated answer backed by retrieved sources."""

    text: str
    sources: list[DocumentSource]


async def answer(
    question: str,
    limit: int = 10,
    source_type: str | None = None,
) -> AnswerResult:
    """Answer a question using RAG: retrieve chunks, inject as context, generate answer."""
    from hermione.llm import answer as llm_answer

    chunks = await search_chunks(question, limit=limit, source_type=source_type)
    if not chunks:
        return AnswerResult(text="No relevant content found in the knowledge base.", sources=[])

    context = [(c.title, c.content) for c in chunks]
    response = await llm_answer(question, context)

    # Deduplicate to one entry per document, then load document-level summary.
    seen_ids: list[uuid.UUID] = []
    for c in chunks:
        if c.document_id not in seen_ids:
            seen_ids.append(c.document_id)

    sources: list[DocumentSource] = []
    async with async_session() as session:
        for doc_id in seen_ids:
            row = await session.execute(
                select(Document)
                .options(joinedload(Document.summary))
                .where(Document.id == doc_id)
            )
            doc = row.scalar_one()
            summary_text = ""
            if doc.summary:
                summary_text = doc.summary.summary or doc.summary.abstract or ""
            sources.append(
                DocumentSource(
                    document_id=doc_id,
                    title=doc.title,
                    summary=summary_text,
                    source_meta=doc.source_meta or {},
                )
            )

    return AnswerResult(text=response, sources=sources)


async def _ranked_chunks(
    query: str,
    limit: int,
    source_type: str | None,
) -> list[tuple[int, uuid.UUID, str, float, str | None, str | None, int | None]]:
    """Run hybrid search and return scored chunks as (chunk_id, doc_id, content, score)."""
    query_embedding = await embed_query(query)

    async with async_session() as session:
        vector_results = await _vector_search(session, query_embedding, limit, source_type)
        fts_results = await _fulltext_search(session, query, limit, source_type)

    fused = _rrf_fuse(vector_results, fts_results)
    ranked = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    best = ranked[0][1] if ranked else 1.0
    scored = [(cid, score / best) for cid, score in ranked]
    scored = [(cid, score) for cid, score in scored if score >= 0.5]

    all_chunks = {r.id: r for r in vector_results + fts_results}
    return [
        (
            chunk_id,
            all_chunks[chunk_id].document_id,
            all_chunks[chunk_id].content,
            score,
            all_chunks[chunk_id].section_path,
            all_chunks[chunk_id].chunk_type,
            all_chunks[chunk_id].page,
        )
        for chunk_id, score in scored
    ]


@dataclass
class _RankedChunk:
    id: int
    document_id: uuid.UUID
    content: str
    rank: int
    section_path: str | None = None
    chunk_type: str | None = None
    page: int | None = None


async def _vector_search(
    session: AsyncSession,
    embedding: list[float],
    limit: int,
    source_type: str | None,
) -> list[_RankedChunk]:
    """Cosine similarity search over chunk embeddings."""
    stmt = (
        select(
            Chunk.id,
            Chunk.document_id,
            Chunk.content,
            Chunk.section_path,
            Chunk.chunk_type,
            Chunk.page,
            Chunk.embedding.cosine_distance(embedding).label("distance"),
        )
        .where(Chunk.embedding.isnot(None))
        .order_by(text("distance"))
        .limit(limit)
    )

    if source_type:
        stmt = stmt.join(Document).where(
            Document.status == DocumentStatus.ready,
            Document.source.has(name=source_type),
        )
    else:
        stmt = stmt.join(Document).where(Document.status == DocumentStatus.ready)

    rows = (await session.execute(stmt)).all()
    return [
        _RankedChunk(
            id=row.id,
            document_id=row.document_id,
            content=row.content,
            rank=i,
            section_path=row.section_path,
            chunk_type=row.chunk_type,
            page=row.page,
        )
        for i, row in enumerate(rows)
    ]


async def _fulltext_search(
    session: AsyncSession,
    query: str,
    limit: int,
    source_type: str | None,
) -> list[_RankedChunk]:
    """Postgres full-text search over chunk content."""
    tsquery = func.plainto_tsquery("english", query)
    tsvector = func.to_tsvector("english", Chunk.content)
    rank = func.ts_rank(tsvector, tsquery).label("rank")

    stmt = (
        select(
            Chunk.id,
            Chunk.document_id,
            Chunk.content,
            Chunk.section_path,
            Chunk.chunk_type,
            Chunk.page,
            rank,
        )
        .where(tsvector.op("@@")(tsquery))
        .order_by(text("rank desc"))
        .limit(limit)
    )

    if source_type:
        stmt = stmt.join(Document).where(
            Document.status == DocumentStatus.ready,
            Document.source.has(name=source_type),
        )
    else:
        stmt = stmt.join(Document).where(Document.status == DocumentStatus.ready)

    rows = (await session.execute(stmt)).all()
    return [
        _RankedChunk(
            id=row.id,
            document_id=row.document_id,
            content=row.content,
            rank=i,
            section_path=row.section_path,
            chunk_type=row.chunk_type,
            page=row.page,
        )
        for i, row in enumerate(rows)
    ]


def _rrf_fuse(*ranked_lists: list[_RankedChunk]) -> dict[int, float]:
    """Reciprocal Rank Fusion across multiple ranked result lists."""
    scores: dict[int, float] = {}
    for ranked in ranked_lists:
        for chunk in ranked:
            scores[chunk.id] = scores.get(chunk.id, 0.0) + 1.0 / (_RRF_K + chunk.rank + 1)
    return scores
