"""Graph service — entity and relationship CRUD for GraphRAG-lite."""

import logging
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from hermione.db import async_session
from hermione.models.knowledge import Document, DocumentEntity, Entity, Link, Stream, StreamKind

log = logging.getLogger(__name__)

_JIRA_KEY_PATTERN = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-\d+)\b")
_GITHUB_REF_PATTERN = re.compile(r"\b([\w.-]+/[\w.-]+#\d+)\b")


async def delete_orphan_entities(session: AsyncSession) -> int:
    """Delete entity rows that are no longer linked to any document."""
    orphan_ids = (
        select(Entity.id)
        .outerjoin(DocumentEntity, DocumentEntity.entity_id == Entity.id)
        .group_by(Entity.id)
        .having(func.count(DocumentEntity.id) == 0)
    )
    result = await session.execute(sa_delete(Entity).where(Entity.id.in_(orphan_ids)))
    return result.rowcount or 0


@dataclass
class EntityResult:
    """An entity with its document count."""

    entity_id: int
    name: str
    entity_type: str
    description: str | None
    document_count: int


@dataclass
class EntityDocument:
    """A document associated with an entity."""

    document_id: uuid.UUID
    title: str
    mention_count: int
    source_meta: dict = field(default_factory=dict)


@dataclass
class ConnectedEntity:
    """An entity that co-occurs with another in shared documents."""

    entity_id: int
    name: str
    entity_type: str
    co_occurrence_count: int


@dataclass
class EntityTypeGroup:
    """Entities of a single type, capped at per_type_limit, with total count."""

    entity_type: str
    entities: list[EntityResult]
    total_count: int


@dataclass
class ConnectedEntityGroup:
    """Connected entities of a single type, capped at 50, with total count."""

    entity_type: str
    entities: list[ConnectedEntity]
    total_count: int


@dataclass
class EntityDetail:
    """An entity with its documents and co-occurring entities."""

    entity: EntityResult
    documents: list[EntityDocument]
    connected_entities: list[ConnectedEntityGroup]


@dataclass
class DocumentLink:
    """A typed relationship between two documents."""

    link_id: int
    other_document_id: uuid.UUID
    other_title: str
    link_type: str
    direction: str  # "outgoing" or "incoming"
    score: float | None
    evidence: str | None


async def upsert_entities(
    session: AsyncSession,
    document_id: uuid.UUID,
    entities: list[dict],
) -> list[Entity]:
    """Upsert entities and create document-entity associations.

    Deduplicates entities by (name, entity_type), case-insensitively.
    Returns the list of Entity objects that were created or found.
    """
    result: list[Entity] = []
    for e in entities:
        name = e["name"].strip()
        entity_type = e["type"].strip().lower()
        description = e.get("description")

        # Case-insensitive dedup
        stmt = select(Entity).where(
            func.lower(Entity.name) == name.lower(),
            Entity.entity_type == entity_type,
        )
        entity = (await session.execute(stmt)).scalar_one_or_none()

        if entity is None:
            entity = Entity(name=name, entity_type=entity_type, description=description)
            session.add(entity)
            await session.flush()
        elif description and not entity.description:
            entity.description = description

        # Upsert the document-entity link
        de_stmt = select(DocumentEntity).where(
            DocumentEntity.document_id == document_id,
            DocumentEntity.entity_id == entity.id,
        )
        de = (await session.execute(de_stmt)).scalar_one_or_none()
        if de is None:
            session.add(DocumentEntity(document_id=document_id, entity_id=entity.id))
        else:
            de.mention_count += 1

        result.append(entity)

    return result


async def compute_document_links(
    session: AsyncSession,
    document_id: uuid.UUID,
) -> int:
    """Create same-topic links to documents sharing entities with this document.

    Requires at least 2 shared entities to create a link. Score is the
    fraction of this document's entities that are shared. Returns the
    number of new links created.
    """
    stmt = select(DocumentEntity.entity_id).where(DocumentEntity.document_id == document_id)
    entity_ids = list((await session.execute(stmt)).scalars().all())
    if not entity_ids:
        return 0

    # Docs with ≥2 shared entities
    overlap_stmt = (
        select(
            DocumentEntity.document_id,
            func.count(DocumentEntity.entity_id).label("shared"),
        )
        .where(
            DocumentEntity.entity_id.in_(entity_ids),
            DocumentEntity.document_id != document_id,
        )
        .group_by(DocumentEntity.document_id)
        .having(func.count(DocumentEntity.entity_id) >= 2)
    )
    rows = (await session.execute(overlap_stmt)).all()

    count = 0
    total = len(entity_ids)
    for row in rows:
        other_id = row.document_id
        shared = row.shared
        score = round(shared / total, 4)

        existing = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == document_id,
                    Link.to_document_id == other_id,
                    Link.link_type == "same-topic",
                )
            )
        ).scalar_one_or_none()

        if existing is None:
            session.add(
                Link(
                    from_document_id=document_id,
                    to_document_id=other_id,
                    link_type="same-topic",
                    score=score,
                    evidence=f"Shares {shared} of {total} entities",
                )
            )
            count += 1

    return count


async def extract_cross_source_links(
    session: AsyncSession,
    document_id: uuid.UUID,
    text: str,
) -> int:
    """Create resolved cross-source ``references`` links for GitHub/Jira docs."""
    if not text.strip():
        return 0

    stream_kind = (
        await session.execute(
            select(Stream.kind)
            .join(Document, Document.stream_id == Stream.id)
            .where(Document.id == document_id)
        )
    ).scalar_one_or_none()

    if stream_kind == StreamKind.github:
        references = list(dict.fromkeys(_JIRA_KEY_PATTERN.findall(text)))
        target_kind = StreamKind.jira
    elif stream_kind == StreamKind.jira:
        references = list(dict.fromkeys(_GITHUB_REF_PATTERN.findall(text)))
        target_kind = StreamKind.github
    else:
        return 0

    if not references:
        return 0

    target_rows = (
        await session.execute(
            select(Document.id, Document.external_id)
            .join(Stream, Document.stream_id == Stream.id)
            .where(
                Document.external_id.in_(references),
                Stream.kind == target_kind,
                Document.id != document_id,
            )
            .order_by(Document.created_at, Document.id)
        )
    ).all()
    if not target_rows:
        return 0

    targets_by_reference: dict[str, list[uuid.UUID]] = {}
    all_target_ids: list[uuid.UUID] = []
    for row in target_rows:
        if row.external_id is None:
            continue
        targets_by_reference.setdefault(row.external_id, []).append(row.id)
        all_target_ids.append(row.id)

    existing_target_ids = set(
        (
            await session.execute(
                select(Link.to_document_id).where(
                    Link.from_document_id == document_id,
                    Link.link_type == "references",
                    Link.to_document_id.in_(all_target_ids),
                )
            )
        ).scalars()
    )

    created = 0
    for reference in references:
        for target_id in targets_by_reference.get(reference, []):
            if target_id in existing_target_ids:
                continue
            session.add(
                Link(
                    from_document_id=document_id,
                    to_document_id=target_id,
                    link_type="references",
                    evidence=f"Mentioned {reference}",
                )
            )
            existing_target_ids.add(target_id)
            created += 1

    return created


async def get_entities(
    query: str = "",
    entity_type: str = "",
    per_type_limit: int = 50,
) -> list[EntityTypeGroup]:
    """List entities grouped by type, up to per_type_limit per type.

    Each group includes all matching entities (for total_count) but only
    returns the top per_type_limit by document count. Groups are sorted
    alphabetically by type.
    """
    async with async_session() as session:
        stmt = (
            select(
                Entity.id,
                Entity.name,
                Entity.entity_type,
                Entity.description,
                func.count(DocumentEntity.id).label("doc_count"),
            )
            .join(DocumentEntity, DocumentEntity.entity_id == Entity.id)
            .group_by(Entity.id)
            .order_by(Entity.entity_type, func.count(DocumentEntity.id).desc())
        )
        if query:
            stmt = stmt.where(Entity.name.ilike(f"%{query}%"))
        if entity_type:
            stmt = stmt.where(Entity.entity_type == entity_type.lower())

        rows = (await session.execute(stmt)).all()

        groups: dict[str, list[EntityResult]] = {}
        for r in rows:
            groups.setdefault(r.entity_type, []).append(
                EntityResult(
                    entity_id=r.id,
                    name=r.name,
                    entity_type=r.entity_type,
                    description=r.description,
                    document_count=r.doc_count,
                )
            )

        return [
            EntityTypeGroup(
                entity_type=etype,
                entities=all_entities[:per_type_limit],
                total_count=len(all_entities),
            )
            for etype, all_entities in sorted(groups.items())
        ]


async def get_entity_documents(entity_id: int) -> list[EntityDocument]:
    """Get all documents associated with an entity."""
    async with async_session() as session:
        stmt = (
            select(DocumentEntity, Document)
            .join(Document, Document.id == DocumentEntity.document_id)
            .where(DocumentEntity.entity_id == entity_id)
            .order_by(DocumentEntity.mention_count.desc())
        )
        rows = (await session.execute(stmt)).all()
        return [
            EntityDocument(
                document_id=row.Document.id,
                title=row.Document.title,
                mention_count=row.DocumentEntity.mention_count,
                source_meta=row.Document.source_meta or {},
            )
            for row in rows
        ]


async def get_entity_detail(entity_id: int) -> EntityDetail | None:
    """Return an entity with its documents and co-occurring entities.

    Connected entities are those appearing in the same documents as this entity,
    ranked by the number of shared documents. Returns None if the entity does
    not exist.
    """
    async with async_session() as session:
        entity = await session.get(Entity, entity_id)
        if entity is None:
            return None

        doc_count = (
            await session.execute(
                select(func.count(DocumentEntity.id)).where(DocumentEntity.entity_id == entity_id)
            )
        ).scalar_one()

        # Documents mentioning this entity.
        doc_stmt = (
            select(DocumentEntity, Document)
            .join(Document, Document.id == DocumentEntity.document_id)
            .where(DocumentEntity.entity_id == entity_id)
            .order_by(DocumentEntity.mention_count.desc())
        )
        doc_rows = (await session.execute(doc_stmt)).all()
        documents = [
            EntityDocument(
                document_id=row.Document.id,
                title=row.Document.title,
                mention_count=row.DocumentEntity.mention_count,
                source_meta=row.Document.source_meta or {},
            )
            for row in doc_rows
        ]

        # Entities co-occurring in those documents.
        doc_ids = [row.Document.id for row in doc_rows]
        connected: list[ConnectedEntity] = []
        if doc_ids:
            self_de = DocumentEntity.__table__.alias("self_de")
            other = DocumentEntity.__table__.alias("other_de")
            cooccur_stmt = (
                select(
                    Entity.id,
                    Entity.name,
                    Entity.entity_type,
                    func.count(func.distinct(other.c.document_id)).label("shared"),
                )
                .select_from(self_de)
                .join(other, other.c.document_id == self_de.c.document_id)
                .join(Entity, Entity.id == other.c.entity_id)
                .where(
                    self_de.c.entity_id == entity_id,
                    other.c.entity_id != entity_id,
                )
                .group_by(Entity.id, Entity.name, Entity.entity_type)
                .order_by(func.count(func.distinct(other.c.document_id)).desc())
            )
            conn_flat = [
                ConnectedEntity(
                    entity_id=row.id,
                    name=row.name,
                    entity_type=row.entity_type,
                    co_occurrence_count=row.shared,
                )
                for row in (await session.execute(cooccur_stmt)).all()
            ]
            conn_groups: dict[str, list[ConnectedEntity]] = {}
            for ce in conn_flat:
                conn_groups.setdefault(ce.entity_type, []).append(ce)
            connected = [
                ConnectedEntityGroup(
                    entity_type=etype,
                    entities=ces[:50],
                    total_count=len(ces),
                )
                for etype, ces in sorted(conn_groups.items())
            ]

        return EntityDetail(
            entity=EntityResult(
                entity_id=entity.id,
                name=entity.name,
                entity_type=entity.entity_type,
                description=entity.description,
                document_count=doc_count,
            ),
            documents=documents,
            connected_entities=connected,
        )


async def get_document_entities(document_id: uuid.UUID) -> list[EntityResult]:
    """Get all entities extracted from a document."""
    async with async_session() as session:
        stmt = (
            select(Entity, DocumentEntity.mention_count)
            .join(DocumentEntity, DocumentEntity.entity_id == Entity.id)
            .where(DocumentEntity.document_id == document_id)
            .order_by(DocumentEntity.mention_count.desc())
        )
        rows = (await session.execute(stmt)).all()
        return [
            EntityResult(
                entity_id=row.Entity.id,
                name=row.Entity.name,
                entity_type=row.Entity.entity_type,
                description=row.Entity.description,
                document_count=row.mention_count,
            )
            for row in rows
        ]


async def get_document_links(document_id: uuid.UUID) -> list[DocumentLink]:
    """Get all typed links for a document (both outgoing and incoming)."""
    async with async_session() as session:
        # Outgoing links
        out_stmt = (
            select(Link, Document)
            .join(Document, Document.id == Link.to_document_id)
            .where(Link.from_document_id == document_id)
            .options(joinedload(Link.to_document))
        )
        out_rows = (await session.execute(out_stmt)).all()

        # Incoming links
        in_stmt = (
            select(Link, Document)
            .join(Document, Document.id == Link.from_document_id)
            .where(Link.to_document_id == document_id)
        )
        in_rows = (await session.execute(in_stmt)).all()

        results: list[DocumentLink] = []
        for row in out_rows:
            results.append(
                DocumentLink(
                    link_id=row.Link.id,
                    other_document_id=row.Document.id,
                    other_title=row.Document.title,
                    link_type=row.Link.link_type,
                    direction="outgoing",
                    score=row.Link.score,
                    evidence=row.Link.evidence,
                )
            )
        for row in in_rows:
            results.append(
                DocumentLink(
                    link_id=row.Link.id,
                    other_document_id=row.Document.id,
                    other_title=row.Document.title,
                    link_type=row.Link.link_type,
                    direction="incoming",
                    score=row.Link.score,
                    evidence=row.Link.evidence,
                )
            )
        return results


async def get_related_document_ids(
    document_ids: list[uuid.UUID],
    exclude_ids: set[uuid.UUID] | None = None,
) -> list[tuple[uuid.UUID, float]]:
    """Find documents related to a set of documents via the links table.

    Returns (document_id, score) pairs for documents not in the input set,
    sorted by score descending.
    """
    if not document_ids:
        return []
    exclude = set(document_ids) | (exclude_ids or set())

    async with async_session() as session:
        stmt = (
            select(Link.to_document_id, func.max(Link.score).label("score"))
            .where(
                Link.from_document_id.in_(document_ids),
                Link.to_document_id.notin_(list(exclude)),
                Link.score.isnot(None),
            )
            .group_by(Link.to_document_id)
            .order_by(func.max(Link.score).desc())
            .limit(10)
        )
        rows = (await session.execute(stmt)).all()
        return [(row.to_document_id, row.score) for row in rows]
