"""Query service — hybrid retrieval with vector search, full-text search, and RRF reranking."""

import logging
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from hermione.db import async_session
from hermione.embed import embed_query
from hermione.models.knowledge import Chunk, Document, DocumentStatus

log = logging.getLogger(__name__)

_RRF_K = 60


@dataclass
class SearchResult:
    """A single search result with provenance."""

    document_id: uuid.UUID
    title: str
    chunk_text: str
    score: float
    summary: str = ""
    source_meta: dict = field(default_factory=dict)


async def search(
    query: str,
    limit: int = 10,
    source_type: str | None = None,
) -> list[SearchResult]:
    """Run hybrid search: vector similarity + full-text, combined with RRF."""
    query_embedding = await embed_query(query)

    async with async_session() as session:
        vector_results = await _vector_search(session, query_embedding, limit * 2, source_type)
        fts_results = await _fulltext_search(session, query, limit * 2, source_type)

    fused = _rrf_fuse(vector_results, fts_results)
    ranked = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    best = ranked[0][1] if ranked else 1.0
    top = [(chunk_id, score / best) for chunk_id, score in ranked]
    top = [(chunk_id, score) for chunk_id, score in top if score >= 0.5]

    all_chunks = {r.id: r for r in vector_results + fts_results}
    results: list[SearchResult] = []

    async with async_session() as session:
        for chunk_id, score in top:
            chunk = all_chunks[chunk_id]
            doc = await session.execute(
                select(Document)
                .options(joinedload(Document.summary))
                .where(Document.id == chunk.document_id)
            )
            doc = doc.scalar_one()
            results.append(
                SearchResult(
                    document_id=doc.id,
                    title=doc.title,
                    chunk_text=chunk.content,
                    score=score,
                    summary=doc.summary.content if doc.summary else "",
                    source_meta=doc.source_meta or {},
                )
            )

    return results


@dataclass
class _RankedChunk:
    id: int
    document_id: uuid.UUID
    content: str
    rank: int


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
        _RankedChunk(id=row.id, document_id=row.document_id, content=row.content, rank=i)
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
        select(Chunk.id, Chunk.document_id, Chunk.content, rank)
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
        _RankedChunk(id=row.id, document_id=row.document_id, content=row.content, rank=i)
        for i, row in enumerate(rows)
    ]


def _rrf_fuse(*ranked_lists: list[_RankedChunk]) -> dict[int, float]:
    """Reciprocal Rank Fusion across multiple ranked result lists."""
    scores: dict[int, float] = {}
    for ranked in ranked_lists:
        for chunk in ranked:
            scores[chunk.id] = scores.get(chunk.id, 0.0) + 1.0 / (_RRF_K + chunk.rank + 1)
    return scores
