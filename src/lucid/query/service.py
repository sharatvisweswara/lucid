"""Query service — hybrid retrieval with vector search, full-text search, and RRF reranking."""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from time import perf_counter

from sqlalchemy import func, literal_column, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from lucid.db import async_session
from lucid.embed import embed_query
from lucid.models.knowledge import Chunk, Document, DocumentEntity, DocumentStatus, StreamKind
from lucid.title_text import decode_title_entities

log = logging.getLogger(__name__)

_RRF_K = 60
_CANDIDATE_MULTIPLIER = 5
_MIN_CANDIDATES = 20
_MAX_VECTOR_DISTANCE = 0.85
_MIN_FULLTEXT_RANK = 0.01
_MIN_NORMALIZED_SCORE = 0.5


@dataclass
class SearchResult:
    """A document-level search result."""

    document_id: uuid.UUID
    title: str
    score: float
    best_chunk: str
    summary: str = ""
    source_name: str = ""
    content_type: str = ""
    source_meta: dict = field(default_factory=dict)
    confirmed_connection_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.title = decode_title_entities(self.title)


@dataclass
class SearchPage:
    """A paginated document-level search response."""

    results: list[SearchResult]
    total_count: int
    limit: int
    offset: int
    search_latency_ms: int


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

    def __post_init__(self) -> None:
        self.title = decode_title_entities(self.title)


@dataclass(frozen=True)
class QueryScope:
    """Optional document constraints shared by Library, Ask, and Search."""

    source_type: str | None = None
    status: DocumentStatus | None = None
    entity: int | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None
    stream_id: uuid.UUID | None = None
    stream_kind: StreamKind | None = None
    origin: str | None = None
    category: str | None = None


async def search(
    query: str,
    limit: int = 10,
    source_type: str | None = None,
    expand: bool = False,
    scope: QueryScope | None = None,
) -> list[SearchResult]:
    """Search for documents and return only the current page of results."""
    page = await search_page(
        query, limit=limit, offset=0, source_type=source_type, expand=expand, scope=scope
    )
    return page.results


async def search_page(
    query: str,
    limit: int = 10,
    offset: int = 0,
    source_type: str | None = None,
    expand: bool = False,
    scope: QueryScope | None = None,
) -> SearchPage:
    """Search for documents. Returns one result per document, deduplicated.

    By default this returns only direct matches. When expand is True, documents
    related to the top results via entity links are appended at the end (score
    capped at 0.4) up to the limit.
    """
    safe_limit = max(limit, 0)
    safe_offset = max(offset, 0)
    started_at = perf_counter()
    ranked_chunks = await _ranked_chunks(
        query,
        max(safe_limit + safe_offset, 10),
        source_type,
        scope,
        include_all_scored=True,
    )

    # keep best chunk per document
    seen: dict[uuid.UUID, tuple[int, float, str]] = {}
    for chunk_id, doc_id, content, score, *_ in ranked_chunks:
        if doc_id not in seen or score > seen[doc_id][1]:
            seen[doc_id] = (chunk_id, score, content)

    ranked_docs = sorted(seen.items(), key=lambda kv: kv[1][1], reverse=True)
    total_count = len(ranked_docs)
    page_scores = ranked_docs[safe_offset : safe_offset + safe_limit] if safe_limit > 0 else []

    results: list[SearchResult] = []
    async with async_session() as session:
        for doc_id, (_, score, best_chunk) in page_scores:
            doc = await session.execute(
                select(Document)
                .options(joinedload(Document.summary), joinedload(Document.source))
                .where(Document.id == doc_id, Document.status == DocumentStatus.ready)
            )
            doc = doc.scalar_one_or_none()
            if doc is None:
                continue
            summary_text = ""
            if doc.summary:
                summary_text = doc.summary.summary or doc.summary.abstract or ""
            results.append(
                SearchResult(
                    document_id=doc.id,
                    title=doc.title,
                    score=score,
                    best_chunk=best_chunk,
                    summary=summary_text,
                    source_name=doc.source.name if doc.source else "",
                    content_type=doc.content_type,
                    source_meta=doc.source_meta or {},
                )
            )

    if expand and results and len(results) < safe_limit and safe_offset == 0:
        results = await _expand_with_related(
            results, safe_limit, scope=scope, source_type=source_type
        )
        total_count = max(total_count, len(results))

    return SearchPage(
        results=results,
        total_count=total_count,
        limit=safe_limit,
        offset=safe_offset,
        search_latency_ms=max(int((perf_counter() - started_at) * 1000), 0),
    )


async def _expand_with_related(
    results: list[SearchResult],
    limit: int,
    *,
    scope: QueryScope | None = None,
    source_type: str | None = None,
) -> list[SearchResult]:
    """Append scoped legacy hints and current explicitly confirmed neighbours."""
    from lucid.graph.service import get_related_document_ids

    existing_ids = {r.document_id for r in results}
    top_ids = [r.document_id for r in results[: min(5, len(results))]]
    related = await get_related_document_ids(top_ids, exclude_ids=existing_ids)
    from lucid.associations.reads import confirmed_for_documents

    async with async_session() as session:
        connections = await confirmed_for_documents(session, top_ids, both=False)
        confirmed_ids = {}
        for connection in connections:
            for participant in connection["participants"]:
                other = uuid.UUID(participant["document_id"])
                if other not in existing_ids:
                    confirmed_ids.setdefault(other, []).append(connection["id"])
        combined = dict(related)
        for doc_id in confirmed_ids:
            combined[doc_id] = max(combined.get(doc_id, 0), 1.0)
        for doc_id, link_score in sorted(
            combined.items(), key=lambda item: (-item[1], str(item[0]))
        ):
            if len(results) >= limit:
                break
            stmt = (
                select(Document)
                .options(joinedload(Document.summary), joinedload(Document.source))
                .where(Document.id == doc_id, Document.status == DocumentStatus.ready)
            )
            stmt = await _apply_scope(stmt, source_type, scope)
            row = await session.execute(stmt)
            doc = row.scalar_one_or_none()
            if doc is None:
                continue
            # Cap related-doc scores below direct results
            adjusted_score = min(link_score * 0.4, 0.4)
            summary_text = ""
            if doc.summary:
                summary_text = doc.summary.summary or doc.summary.abstract or ""
            results.append(
                SearchResult(
                    document_id=doc.id,
                    title=doc.title,
                    score=adjusted_score,
                    best_chunk="",
                    summary=summary_text,
                    source_name=doc.source.name if doc.source else "",
                    content_type=doc.content_type,
                    source_meta=doc.source_meta or {},
                    confirmed_connection_ids=confirmed_ids.get(doc_id, []),
                )
            )
    return results


async def search_chunks(
    query: str,
    limit: int = 20,
    source_type: str | None = None,
    scope: QueryScope | None = None,
) -> list[ChunkResult]:
    """Search for individual chunks. Intended for RAG retrieval."""
    ranked = await _ranked_chunks(query, limit, source_type, scope)

    if not ranked:
        return []

    results: list[ChunkResult] = []
    async with async_session() as session:
        for chunk_id, doc_id, content, score, section_path, chunk_type, page in ranked:
            doc = await session.scalar(
                select(Document).where(
                    Document.id == doc_id, Document.status == DocumentStatus.ready
                )
            )
            if doc is None:
                continue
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
    # Anchor from the top-scoring retrieved chunk for this document, used by the
    # web UI to scroll to the cited passage.
    chunk_id: int | None = None
    section_path: str | None = None
    page: int | None = None
    order: int | None = None
    text: str | None = None

    def __post_init__(self) -> None:
        self.title = decode_title_entities(self.title)


@dataclass
class AnswerResult:
    """An LLM-generated answer backed by retrieved sources."""

    text: str
    sources: list[DocumentSource]
    connection_context: dict | None = None


async def answer(
    question: str,
    limit: int = 10,
    source_type: str | None = None,
    scope: QueryScope | None = None,
) -> AnswerResult:
    """Answer a question using RAG: retrieve chunks, inject as context, generate answer."""
    from lucid.llm import answer as llm_answer

    chunks = await search_chunks(question, limit=limit, source_type=source_type, scope=scope)
    if not chunks:
        return AnswerResult(text="No relevant content found in the knowledge base.", sources=[])

    context = [(c.title, c.content) for c in chunks]
    from lucid.associations.context import answer_context

    async with async_session() as session:
        confirmed = await answer_context(session, {chunk.document_id for chunk in chunks})
    kwargs = {"confirmed_connections": confirmed} if confirmed else {}
    from lucid.ingest.policy import require_document_context
    from lucid.pipeline_models import pipeline_scope, selected

    context_ids = {chunk.document_id for chunk in chunks}
    if confirmed:
        context_ids.update(
            source["document_id"]
            for connection in confirmed["connections"]
            for source in connection["sources"]
        )
    route = await selected("ask")
    await require_document_context(context_ids, route)
    with pipeline_scope(routes={"ask": route}):
        response = await llm_answer(question, context, **kwargs)
    from lucid.associations.indexing import enabled
    from lucid.understanding.evidence import fingerprint

    metadata = None
    if enabled() or confirmed:
        metadata = {
            "document_ids": [str(key) for key in sorted({chunk.document_id for chunk in chunks})],
            "fingerprint": fingerprint(confirmed),
        }
        from lucid.associations.cache import ConnectionContextChanged, current

        async with async_session() as session:
            if not await current(session, metadata):
                raise ConnectionContextChanged()

    # Deduplicate to one entry per document, keeping the first (highest-scoring)
    # chunk as the anchor for the citation jump.
    anchor_by_doc: dict[uuid.UUID, ChunkResult] = {}
    seen_ids: list[uuid.UUID] = []
    for c in chunks:
        if c.document_id not in anchor_by_doc:
            anchor_by_doc[c.document_id] = c
            seen_ids.append(c.document_id)

    sources: list[DocumentSource] = []
    async with async_session() as session:
        for doc_id in seen_ids:
            anchor = anchor_by_doc[doc_id]
            row = await session.execute(
                select(Document).options(joinedload(Document.summary)).where(Document.id == doc_id)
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
                    chunk_id=anchor.chunk_id,
                    section_path=anchor.section_path,
                    page=anchor.page,
                    text=anchor.content,
                )
            )

    return AnswerResult(text=response, sources=sources, connection_context=metadata)


async def _ranked_chunks(
    query: str,
    limit: int,
    source_type: str | None,
    scope: QueryScope | None = None,
    *,
    include_all_scored: bool = False,
) -> list[tuple[int, uuid.UUID, str, float, str | None, str | None, int | None]]:
    """Run hybrid search and return scored chunks as (chunk_id, doc_id, content, score)."""
    cleaned = query.strip()
    if not cleaned or limit <= 0:
        return []

    from lucid.ingest.policy import ProcessingPolicyError, is_restricted, require_local_embedding
    from lucid.models.knowledge import Stream

    private_scope = is_restricted({}, source_type) or bool(
        scope and (is_restricted({}, scope.source_type) or is_restricted({}, scope.stream_kind))
    )
    if scope and scope.stream_id and not private_scope:
        async with async_session() as session:
            kind = await session.scalar(select(Stream.kind).where(Stream.id == scope.stream_id))
            private_scope = is_restricted({}, kind)
    try:
        if private_scope:
            require_local_embedding()
        query_embedding = await embed_query(cleaned)
    except ProcessingPolicyError:
        # Full-text retrieval stays inside PostgreSQL and serves protected
        # queries even when the index requires a hosted embedding service.
        query_embedding = None
    candidate_limit = max(limit * _CANDIDATE_MULTIPLIER, _MIN_CANDIDATES)

    async with async_session() as session:
        vector_results = (
            await _vector_search(session, query_embedding, candidate_limit, source_type, scope)
            if query_embedding is not None
            else []
        )
        fts_results = await _fulltext_search(session, cleaned, candidate_limit, source_type, scope)

    fused = _rrf_fuse(vector_results, fts_results)
    ranked = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)
    if not include_all_scored:
        ranked = ranked[:limit]
    best = ranked[0][1] if ranked else 1.0
    scored = [(cid, score / best) for cid, score in ranked]
    scored = [(cid, score) for cid, score in scored if score >= _MIN_NORMALIZED_SCORE]

    all_chunks = _merge_ranked_chunks(vector_results, fts_results)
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
    vector_distance: float | None = None
    text_rank: float | None = None


async def _apply_scope(stmt, source_type: str | None, scope: QueryScope | None):
    """Apply Library-compatible constraints to a query already joined to Document."""
    if source_type:
        stmt = stmt.where(Document.source.has(name=source_type))
    if scope is None:
        return stmt
    if scope.category:
        from lucid.understanding.corrections import category_condition

        stmt = stmt.where(category_condition(scope.category))
    if scope.source_type:
        stmt = stmt.where(Document.source.has(name=scope.source_type))
    # Searchable chunks only exist for ready documents; retain that invariant
    # even when a Library status filter is carried into the request.
    if scope.status is not None and scope.status != DocumentStatus.ready:
        stmt = stmt.where(Document.status == scope.status)
    if scope.entity is not None:
        from lucid.graph.service import resolve_entity_scope_id

        entity_id = await resolve_entity_scope_id(scope.entity)
        stmt = stmt.where(
            Document.id.in_(
                select(DocumentEntity.document_id).where(DocumentEntity.entity_id == entity_id)
            )
        )
    if scope.created_from is not None:
        stmt = stmt.where(Document.created_at >= scope.created_from)
    if scope.created_to is not None:
        stmt = stmt.where(Document.created_at <= scope.created_to)
    if scope.stream_id is not None:
        stmt = stmt.where(Document.stream_id == scope.stream_id)
    if scope.stream_kind is not None:
        from lucid.models.knowledge import Stream

        stmt = stmt.join(Stream, Stream.id == Document.stream_id).where(
            Stream.kind == scope.stream_kind
        )
    if scope.origin == "stream":
        stmt = stmt.where(Document.stream_id.is_not(None))
    elif scope.origin == "manual":
        stmt = stmt.where(Document.stream_id.is_(None))
    return stmt


async def _vector_search(
    session: AsyncSession,
    embedding: list[float],
    limit: int,
    source_type: str | None,
    scope: QueryScope | None = None,
) -> list[_RankedChunk]:
    """Cosine similarity search over chunk embeddings."""
    distance = Chunk.embedding.cosine_distance(embedding)
    stmt = (
        select(
            Chunk.id,
            Chunk.document_id,
            Chunk.content,
            Chunk.section_path,
            Chunk.chunk_type,
            Chunk.page,
            distance.label("distance"),
        )
        .where(
            Chunk.embedding.isnot(None),
            distance <= _MAX_VECTOR_DISTANCE,
        )
        .order_by(text("distance"))
        .limit(limit)
    )

    stmt = stmt.join(Document).where(Document.status == DocumentStatus.ready)
    stmt = await _apply_scope(stmt, source_type, scope)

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
            vector_distance=float(row.distance),
        )
        for i, row in enumerate(rows)
    ]


async def _fulltext_search(
    session: AsyncSession,
    query: str,
    limit: int,
    source_type: str | None,
    scope: QueryScope | None = None,
) -> list[_RankedChunk]:
    """Postgres full-text search over chunk content."""
    tsquery = func.websearch_to_tsquery("english", query)
    chunk_vector = func.to_tsvector("english", func.coalesce(Chunk.content, ""))
    section_vector = func.to_tsvector("english", func.coalesce(Chunk.section_path, ""))
    title_vector = func.to_tsvector("english", func.coalesce(Document.title, ""))
    weighted_vector = (
        func.setweight(title_vector, literal_column("'A'"))
        .op("||")(func.setweight(section_vector, literal_column("'B'")))
        .op("||")(func.setweight(chunk_vector, literal_column("'C'")))
    )
    rank = func.ts_rank_cd(weighted_vector, tsquery, 32).label("rank")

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
        .join(Document)
        .where(
            or_(
                chunk_vector.op("@@")(tsquery),
                section_vector.op("@@")(tsquery),
                title_vector.op("@@")(tsquery),
            ),
            rank >= _MIN_FULLTEXT_RANK,
        )
        .order_by(text("rank desc"))
        .limit(limit)
    )

    stmt = stmt.where(Document.status == DocumentStatus.ready)
    stmt = await _apply_scope(stmt, source_type, scope)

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
            text_rank=float(row.rank),
        )
        for i, row in enumerate(rows)
    ]


def _rrf_fuse(*ranked_lists: list[_RankedChunk]) -> dict[int, float]:
    """Reciprocal Rank Fusion across multiple ranked result lists."""
    scores: dict[int, float] = {}
    for ranked in ranked_lists:
        max_text_rank = max((chunk.text_rank or 0.0 for chunk in ranked), default=0.0)
        for chunk in ranked:
            quality = _evidence_quality(chunk, max_text_rank)
            if quality <= 0:
                continue
            scores[chunk.id] = scores.get(chunk.id, 0.0) + quality / (_RRF_K + chunk.rank + 1)
    return scores


def _evidence_quality(chunk: _RankedChunk, max_text_rank: float) -> float:
    """Normalize raw evidence into a small multiplier for rank fusion."""
    if chunk.vector_distance is not None:
        return max(0.0, 1.0 - (chunk.vector_distance / _MAX_VECTOR_DISTANCE))
    if chunk.text_rank is not None and max_text_rank > 0:
        return min(1.0, chunk.text_rank / max_text_rank)
    return 0.0


def _merge_ranked_chunks(*ranked_lists: list[_RankedChunk]) -> dict[int, _RankedChunk]:
    """Merge vector and full-text evidence for chunks that appear in both lists."""
    chunks: dict[int, _RankedChunk] = {}
    for ranked in ranked_lists:
        for chunk in ranked:
            existing = chunks.get(chunk.id)
            if existing is None:
                chunks[chunk.id] = chunk
                continue
            existing.rank = min(existing.rank, chunk.rank)
            if chunk.vector_distance is not None:
                existing.vector_distance = chunk.vector_distance
            if chunk.text_rank is not None:
                existing.text_rank = chunk.text_rank
    return chunks
