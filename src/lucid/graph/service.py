"""Graph service — entity and relationship CRUD for GraphRAG-lite."""

import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import delete as sa_delete
from sqlalchemy import exists, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, joinedload

from lucid.db import async_session
from lucid.graph.names import entity_name_key
from lucid.models.knowledge import (
    Document,
    DocumentEntity,
    DocumentStatus,
    Entity,
    EntityAlias,
    EntityCurationEvent,
    Link,
    Stream,
    StreamKind,
)

log = logging.getLogger(__name__)

_JIRA_KEY_PATTERN = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-\d+)\b")
_GITHUB_REF_PATTERN = re.compile(r"\b([\w.-]+/[\w.-]+#\d+)\b")
_VALID_ENTITY_TYPES = frozenset(
    {"person", "organization", "project", "product", "location", "event"}
)


class EntityCurationError(ValueError):
    """Stable service-layer error for entity curation policy failures."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


async def _advisory_name_locks(
    session: AsyncSession,
    keys: set[tuple[str, str]],
) -> None:
    """Serialize writes for spelling/type pairs that do not yet have rows."""
    for entity_type, name_key in sorted(keys):
        await session.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": f"lucid:entity:{entity_type}:{name_key}"},
        )


async def _advisory_idempotency_lock(session: AsyncSession, idempotency_key: str) -> None:
    """Serialize curation requests that claim the same idempotency key."""
    await session.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
        {"lock_key": f"lucid:entity-curation:idempotency:{idempotency_key}"},
    )


async def delete_orphan_entities(
    session: AsyncSession, *, candidates: list[int] | None = None
) -> int:
    """Delete unreferenced active entities while retaining curation history."""
    redirect = aliased(Entity)
    orphan_ids = (
        select(Entity.id)
        .outerjoin(DocumentEntity, DocumentEntity.entity_id == Entity.id)
        .outerjoin(EntityAlias, EntityAlias.canonical_entity_id == Entity.id)
        .where(
            Entity.canonical_entity_id.is_(None),
            ~exists().where(redirect.canonical_entity_id == Entity.id),
            ~exists().where(EntityCurationEvent.canonical_entity_id == Entity.id),
            ~exists().where(EntityCurationEvent.source_entity_id == Entity.id),
        )
        .group_by(Entity.id)
        .having(
            func.count(DocumentEntity.id) == 0,
            func.count(EntityAlias.id) == 0,
        )
    )
    if candidates is not None:
        if not candidates:
            return 0
        orphan_ids = orphan_ids.where(Entity.id.in_(candidates))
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
    identity_scope: str = "global"


@dataclass(frozen=True)
class EntityAliasResult:
    """A manual alias or retained merged-source spelling."""

    alias_id: int | None
    canonical_entity_id: int
    name: str
    name_key: str
    entity_type: str
    created_at: datetime | None
    source_entity_id: int | None = None


@dataclass(frozen=True)
class ResolvedEntity:
    """An entity resolution together with redirect metadata."""

    entity: Entity
    resolved_from_entity_id: int | None = None
    resolved_from_name: str | None = None


@dataclass(frozen=True)
class CurationEventResult:
    """Compact append-only curation history item."""

    event_id: uuid.UUID
    operation: str
    canonical_entity_id: int | None
    source_entity_id: int | None
    payload: dict
    created_at: datetime


@dataclass(frozen=True)
class EntityCurationResult:
    """Outcome of an alias or merge mutation."""

    operation: str
    canonical_entity: EntityResult
    source_entity_id: int | None = None
    affected_document_count: int = 0
    impact_document_ids: tuple[uuid.UUID, ...] = ()
    idempotent: bool = False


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
    resolved_from_entity_id: int | None = None
    aliases: list[EntityAliasResult] = field(default_factory=list)
    curation_events: list[CurationEventResult] = field(default_factory=list)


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
    """Resolve extracted spellings and aggregate mentions onto canonical entities."""
    normalized: dict[tuple[str, str], dict] = {}
    for item in entities:
        name = str(item.get("name") or "").strip()
        entity_type = str(item.get("type") or "").strip().lower()
        if not name or entity_type not in _VALID_ENTITY_TYPES:
            continue
        key = entity_name_key(name)
        entry = normalized.setdefault(
            (key, entity_type),
            {
                "name": name,
                "description": item.get("description"),
                "mention_count": 0,
            },
        )
        if not entry["description"] and item.get("description"):
            entry["description"] = item["description"]
        entry["mention_count"] += max(int(item.get("mention_count", 1)), 1)

    resolved_counts: dict[int, int] = {}
    resolved_entities: dict[int, Entity] = {}
    result: list[Entity] = []
    for (name_key, entity_type), entry in normalized.items():
        await _advisory_name_locks(session, {(entity_type, name_key)})
        resolved = await _resolve_entity_name(session, name_key, entity_type)
        entity = resolved.entity if resolved is not None else None
        if entity is None:
            entity = Entity(
                name=entry["name"],
                name_key=name_key,
                entity_type=entity_type,
                description=entry["description"],
            )
            session.add(entity)
            await session.flush()
        elif entry["description"] and not entity.description:
            entity.description = entry["description"]

        resolved_entities[entity.id] = entity
        resolved_counts[entity.id] = resolved_counts.get(entity.id, 0) + entry["mention_count"]
        if entity not in result:
            result.append(entity)

    for entity_id, mention_count in resolved_counts.items():
        statement = pg_insert(DocumentEntity).values(
            document_id=document_id,
            entity_id=entity_id,
            mention_count=mention_count,
        )
        await session.execute(
            statement.on_conflict_do_update(
                constraint="uq_document_entities",
                set_={
                    "mention_count": DocumentEntity.mention_count
                    + statement.excluded.mention_count
                },
            )
        )

    return result


async def _resolve_entity_id(
    session: AsyncSession,
    entity_id: int,
    *,
    for_update: bool = False,
) -> ResolvedEntity | None:
    statement = select(Entity).where(Entity.id == entity_id)
    if for_update:
        statement = statement.with_for_update()
    entity = (await session.execute(statement)).scalar_one_or_none()
    if entity is None:
        return None
    if entity.canonical_entity_id is None:
        return ResolvedEntity(entity=entity)

    canonical_statement = select(Entity).where(Entity.id == entity.canonical_entity_id)
    if for_update:
        canonical_statement = canonical_statement.with_for_update()
    canonical = (await session.execute(canonical_statement)).scalar_one_or_none()
    if canonical is None or canonical.canonical_entity_id is not None:
        raise RuntimeError(f"invalid entity redirect chain from {entity.id}")
    return ResolvedEntity(
        entity=canonical,
        resolved_from_entity_id=entity.id,
        resolved_from_name=entity.name,
    )


async def _resolve_entity_name(
    session: AsyncSession,
    name_key: str,
    entity_type: str,
) -> ResolvedEntity | None:
    active = (
        await session.execute(
            select(Entity).where(
                Entity.name_key == name_key,
                Entity.entity_type == entity_type,
                Entity.identity_scope == "global",
                Entity.canonical_entity_id.is_(None),
            )
        )
    ).scalar_one_or_none()
    alias = (
        await session.execute(
            select(EntityAlias, Entity)
            .join(Entity, Entity.id == EntityAlias.canonical_entity_id)
            .where(
                EntityAlias.name_key == name_key,
                EntityAlias.entity_type == entity_type,
                Entity.canonical_entity_id.is_(None),
            )
        )
    ).first()
    retired = (
        (
            await session.execute(
                select(Entity).where(
                    Entity.name_key == name_key,
                    Entity.entity_type == entity_type,
                    Entity.canonical_entity_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )

    candidates: dict[int, ResolvedEntity] = {}
    if active is not None:
        candidates[active.id] = ResolvedEntity(entity=active)
    if alias is not None:
        candidates[alias.Entity.id] = ResolvedEntity(
            entity=alias.Entity,
            resolved_from_name=alias.EntityAlias.name,
        )
    for source in retired:
        resolved = await _resolve_entity_id(session, source.id)
        if resolved is not None:
            candidates[resolved.entity.id] = resolved
    if len(candidates) > 1:
        raise RuntimeError(
            f"entity spelling {name_key!r}/{entity_type!r} has multiple canonical owners"
        )
    return next(iter(candidates.values()), None)


async def resolve_entity_scope_id(entity_id: int) -> int:
    """Resolve a bookmarked retired ID for Library and Intelligence filters."""
    async with async_session() as session:
        resolved = await _resolve_entity_id(session, entity_id)
        return resolved.entity.id if resolved is not None else entity_id


async def _document_ids_for_entities(
    session: AsyncSession,
    entity_ids: set[int],
) -> set[uuid.UUID]:
    if not entity_ids:
        return set()
    return set(
        (
            await session.execute(
                select(DocumentEntity.document_id)
                .where(DocumentEntity.entity_id.in_(entity_ids))
                .distinct()
            )
        ).scalars()
    )


async def _entity_ids_for_document(
    session: AsyncSession,
    document_id: uuid.UUID,
) -> set[int]:
    return set(
        (
            await session.execute(
                select(DocumentEntity.entity_id).where(DocumentEntity.document_id == document_id)
            )
        ).scalars()
    )


async def document_entity_impact_set(
    session: AsyncSession,
    document_id: uuid.UUID,
) -> set[uuid.UUID]:
    """Return documents whose generated links may change with this document."""
    entity_ids = await _entity_ids_for_document(session, document_id)
    impacted = await _document_ids_for_entities(session, entity_ids)
    impacted.add(document_id)
    return impacted


async def reconcile_document_links(
    session: AsyncSession,
    document_ids: set[uuid.UUID],
) -> int:
    """Deterministically replace outgoing same-topic rows for an impact set."""
    if not document_ids:
        return 0
    ordered_ids = sorted(document_ids, key=str)
    existing_pairs = set(
        (
            await session.execute(
                select(Link.from_document_id, Link.to_document_id).where(
                    Link.from_document_id.in_(ordered_ids),
                    Link.link_type == "same-topic",
                )
            )
        ).tuples()
    )
    await session.execute(
        sa_delete(Link).where(
            Link.from_document_id.in_(ordered_ids),
            Link.link_type == "same-topic",
        )
    )

    new_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for from_document_id in ordered_ids:
        entity_ids = await _entity_ids_for_document(session, from_document_id)
        total = len(entity_ids)
        if total < 2:
            continue
        overlaps = (
            await session.execute(
                select(
                    DocumentEntity.document_id,
                    func.count(DocumentEntity.entity_id).label("shared"),
                )
                .where(
                    DocumentEntity.entity_id.in_(entity_ids),
                    DocumentEntity.document_id != from_document_id,
                )
                .group_by(DocumentEntity.document_id)
                .having(func.count(DocumentEntity.entity_id) >= 2)
                .order_by(DocumentEntity.document_id)
            )
        ).all()
        for overlap in overlaps:
            shared = overlap.shared
            session.add(
                Link(
                    from_document_id=from_document_id,
                    to_document_id=overlap.document_id,
                    link_type="same-topic",
                    score=round(shared / total, 4),
                    evidence=f"Shares {shared} of {total} entities",
                )
            )
            new_pairs.add((from_document_id, overlap.document_id))
    return len(new_pairs - existing_pairs)


async def compute_document_links(
    session: AsyncSession,
    document_id: uuid.UUID,
) -> int:
    """Reconcile this document's outgoing generated same-topic links."""
    return await reconcile_document_links(session, {document_id})


async def reconcile_processed_document_links(
    session: AsyncSession,
    document_id: uuid.UUID,
    pre_document_ids: set[uuid.UUID] | None = None,
) -> int:
    """Reconcile ordinary ingest/reprocess over the complete pre/post impact set."""
    impact = set(pre_document_ids or ())
    impact.update(await document_entity_impact_set(session, document_id))
    return await reconcile_document_links(session, impact)


def _alias_result(alias: EntityAlias) -> EntityAliasResult:
    return EntityAliasResult(
        alias_id=alias.id,
        canonical_entity_id=alias.canonical_entity_id,
        name=alias.name,
        name_key=alias.name_key,
        entity_type=alias.entity_type,
        created_at=alias.created_at,
    )


async def _entity_result(session: AsyncSession, entity: Entity) -> EntityResult:
    document_count = (
        await session.execute(
            select(func.count(DocumentEntity.id)).where(DocumentEntity.entity_id == entity.id)
        )
    ).scalar_one()
    return EntityResult(
        entity_id=entity.id,
        name=entity.name,
        entity_type=entity.entity_type,
        description=entity.description,
        document_count=document_count,
        identity_scope=entity.identity_scope,
    )


async def add_entity_alias(entity_id: int, name: str) -> EntityAliasResult:
    """Add an exact spelling alias to an active canonical entity."""
    display_name = name.strip()
    if not display_name:
        raise EntityCurationError("invalid_alias", "alias name must not be blank")
    name_key = entity_name_key(display_name)

    async with async_session() as session, session.begin():
        target_snapshot = (
            await session.execute(select(Entity).where(Entity.id == entity_id))
        ).scalar_one_or_none()
        if target_snapshot is None:
            raise EntityCurationError("entity_not_found", f"entity {entity_id} not found")
        await _advisory_name_locks(
            session,
            {
                (target_snapshot.entity_type, target_snapshot.name_key),
                (target_snapshot.entity_type, name_key),
            },
        )
        target = (
            await session.execute(select(Entity).where(Entity.id == entity_id).with_for_update())
        ).scalar_one_or_none()
        if target is None:
            raise EntityCurationError("entity_not_found", f"entity {entity_id} not found")
        if target.canonical_entity_id is not None:
            raise EntityCurationError(
                "entity_retired",
                f"entity {entity_id} is retired and cannot own aliases",
            )
        if name_key == target.name_key:
            raise EntityCurationError(
                "invalid_alias",
                "the canonical entity name is already an implicit alias",
            )

        await session.execute(
            select(EntityAlias)
            .where(
                EntityAlias.entity_type == target.entity_type,
                EntityAlias.name_key.in_({target.name_key, name_key}),
            )
            .with_for_update()
        )
        active_owner = (
            await session.execute(
                select(Entity).where(
                    Entity.entity_type == target.entity_type,
                    Entity.name_key == name_key,
                    Entity.canonical_entity_id.is_(None),
                )
            )
        ).scalar_one_or_none()
        if active_owner is not None:
            raise EntityCurationError(
                "alias_conflict",
                f"alias spelling is owned by active entity {active_owner.id}",
            )
        retired_owner = (
            (
                await session.execute(
                    select(Entity.id).where(
                        Entity.entity_type == target.entity_type,
                        Entity.name_key == name_key,
                        Entity.canonical_entity_id.is_not(None),
                    )
                )
            )
            .scalars()
            .first()
        )
        if retired_owner is not None:
            raise EntityCurationError(
                "alias_conflict",
                f"alias spelling is retained by retired entity {retired_owner}",
            )
        existing = (
            await session.execute(
                select(EntityAlias).where(
                    EntityAlias.entity_type == target.entity_type,
                    EntityAlias.name_key == name_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            if existing.canonical_entity_id == target.id:
                return _alias_result(existing)
            raise EntityCurationError(
                "alias_conflict",
                f"alias spelling belongs to another entity {existing.canonical_entity_id}",
            )

        alias = EntityAlias(
            canonical_entity_id=target.id,
            name=display_name,
            name_key=name_key,
            entity_type=target.entity_type,
        )
        session.add(alias)
        await session.flush()
        session.add(
            EntityCurationEvent(
                operation="alias_added",
                canonical_entity_id=target.id,
                payload={
                    "alias_id": alias.id,
                    "name": alias.name,
                    "name_key": alias.name_key,
                    "entity_type": alias.entity_type,
                },
            )
        )
        await session.flush()
        return _alias_result(alias)


async def remove_entity_alias(entity_id: int, alias_id: int) -> EntityAliasResult:
    """Remove one manual alias without rewriting historic mentions."""
    async with async_session() as session, session.begin():
        target_snapshot = (
            await session.execute(select(Entity).where(Entity.id == entity_id))
        ).scalar_one_or_none()
        alias_snapshot = (
            await session.execute(select(EntityAlias).where(EntityAlias.id == alias_id))
        ).scalar_one_or_none()
        keys = (
            {(target_snapshot.entity_type, target_snapshot.name_key)}
            if target_snapshot is not None
            else set()
        )
        if alias_snapshot is not None:
            keys.add((alias_snapshot.entity_type, alias_snapshot.name_key))
        await _advisory_name_locks(session, keys)

        target = (
            await session.execute(select(Entity).where(Entity.id == entity_id).with_for_update())
        ).scalar_one_or_none()
        if target is None:
            raise EntityCurationError("entity_not_found", f"entity {entity_id} not found")
        if target.canonical_entity_id is not None:
            raise EntityCurationError(
                "entity_retired",
                f"entity {entity_id} is retired and cannot own aliases",
            )
        alias = (
            await session.execute(
                select(EntityAlias).where(EntityAlias.id == alias_id).with_for_update()
            )
        ).scalar_one_or_none()
        if alias is None or alias.canonical_entity_id != target.id:
            raise EntityCurationError(
                "alias_not_found",
                f"alias {alias_id} not found for entity {entity_id}",
            )
        result = _alias_result(alias)
        session.add(
            EntityCurationEvent(
                operation="alias_removed",
                canonical_entity_id=target.id,
                payload={
                    "alias_id": alias.id,
                    "name": alias.name,
                    "name_key": alias.name_key,
                    "entity_type": alias.entity_type,
                },
            )
        )
        await session.delete(alias)
        return result


async def list_entity_aliases(entity_id: int) -> list[EntityAliasResult]:
    """List manual aliases for a canonical entity, resolving an old source ID."""
    async with async_session() as session:
        resolved = await _resolve_entity_id(session, entity_id)
        if resolved is None:
            raise EntityCurationError("entity_not_found", f"entity {entity_id} not found")
        aliases = (
            await session.execute(
                select(EntityAlias)
                .where(EntityAlias.canonical_entity_id == resolved.entity.id)
                .order_by(EntityAlias.name_key, EntityAlias.id)
            )
        ).scalars()
        return [_alias_result(alias) for alias in aliases]


async def merge_entities(
    source_id: int,
    target_id: int,
    idempotency_key: str | None = None,
) -> EntityCurationResult:
    """Move source evidence to a selected same-type canonical destination."""
    if source_id == target_id:
        raise EntityCurationError("invalid_merge", "an entity cannot be merged into itself")

    async with async_session() as session, session.begin():
        if idempotency_key is not None:
            await _advisory_idempotency_lock(session, idempotency_key)
            prior_event = (
                await session.execute(
                    select(EntityCurationEvent).where(
                        EntityCurationEvent.idempotency_key == idempotency_key
                    )
                )
            ).scalar_one_or_none()
            if prior_event is not None and (
                prior_event.operation != "merge"
                or prior_event.source_entity_id != source_id
                or prior_event.canonical_entity_id != target_id
            ):
                raise EntityCurationError(
                    "idempotency_conflict",
                    "idempotency key was already used for another curation operation",
                )
        else:
            prior_event = None

        entity_snapshots = (
            (
                await session.execute(
                    select(Entity).where(Entity.id.in_({source_id, target_id})).order_by(Entity.id)
                )
            )
            .scalars()
            .all()
        )
        snapshot_by_id = {entity.id: entity for entity in entity_snapshots}
        source_snapshot = snapshot_by_id.get(source_id)
        target_snapshot = snapshot_by_id.get(target_id)
        if source_snapshot is None or target_snapshot is None:
            missing = source_id if source_snapshot is None else target_id
            raise EntityCurationError("entity_not_found", f"entity {missing} not found")
        redirected_snapshots = (
            (await session.execute(select(Entity).where(Entity.canonical_entity_id == source_id)))
            .scalars()
            .all()
        )
        alias_snapshots = (
            (
                await session.execute(
                    select(EntityAlias).where(
                        EntityAlias.entity_type == source_snapshot.entity_type,
                        EntityAlias.canonical_entity_id.in_({source_id, target_id}),
                    )
                )
            )
            .scalars()
            .all()
        )
        await _advisory_name_locks(
            session,
            {
                (entity.entity_type, entity.name_key)
                for entity in [source_snapshot, target_snapshot, *redirected_snapshots]
            }
            | {(alias.entity_type, alias.name_key) for alias in alias_snapshots},
        )

        locked_rows = (
            (
                await session.execute(
                    select(Entity)
                    .where(Entity.id.in_({source_id, target_id}))
                    .order_by(Entity.id)
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        by_id = {entity.id: entity for entity in locked_rows}
        source = by_id.get(source_id)
        target = by_id.get(target_id)
        if source is None or target is None:
            missing = source_id if source is None else target_id
            raise EntityCurationError("entity_not_found", f"entity {missing} not found")
        if target.canonical_entity_id is not None:
            raise EntityCurationError(
                "entity_retired",
                f"target entity {target_id} is retired and cannot receive a merge",
            )
        if source.canonical_entity_id is not None:
            if source.canonical_entity_id != target.id:
                raise EntityCurationError(
                    "merge_conflict",
                    f"entity {source_id} already resolves to {source.canonical_entity_id}",
                )
            replay_event = prior_event
            if replay_event is None:
                replay_event = (
                    await session.execute(
                        select(EntityCurationEvent)
                        .where(
                            EntityCurationEvent.source_entity_id == source.id,
                            EntityCurationEvent.operation.in_(
                                {"merge", "migration_normalization"}
                            ),
                        )
                        .order_by(
                            EntityCurationEvent.created_at.desc(),
                            EntityCurationEvent.id.desc(),
                        )
                        .limit(1)
                    )
                ).scalar_one_or_none()
            replay_payload = replay_event.payload if replay_event is not None else {}
            return EntityCurationResult(
                operation="merge",
                canonical_entity=await _entity_result(session, target),
                source_entity_id=source.id,
                affected_document_count=int(replay_payload.get("affected_document_count", 0)),
                impact_document_ids=tuple(
                    uuid.UUID(str(value))
                    for value in replay_payload.get("impact_document_ids", [])
                ),
                idempotent=True,
            )
        if source.entity_type != target.entity_type:
            raise EntityCurationError(
                "type_mismatch",
                "source and target entities must have the same type",
            )

        redirected_sources = (
            (
                await session.execute(
                    select(Entity)
                    .where(Entity.canonical_entity_id == source.id)
                    .order_by(Entity.id)
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        aliases = (
            (
                await session.execute(
                    select(EntityAlias)
                    .where(
                        EntityAlias.entity_type == source.entity_type,
                        EntityAlias.canonical_entity_id.in_({source.id, target.id}),
                    )
                    .order_by(EntityAlias.id)
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        associations = (
            (
                await session.execute(
                    select(DocumentEntity)
                    .where(DocumentEntity.entity_id.in_({source.id, target.id}))
                    .order_by(DocumentEntity.document_id, DocumentEntity.entity_id)
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        source_rows = {
            association.document_id: association
            for association in associations
            if association.entity_id == source.id
        }
        target_rows = {
            association.document_id: association
            for association in associations
            if association.entity_id == target.id
        }
        pre_documents = set(source_rows) | set(target_rows)
        source_counts = {
            str(document_id): association.mention_count
            for document_id, association in source_rows.items()
        }
        destination_collisions = {
            str(document_id): target_rows[document_id].mention_count
            for document_id in source_rows.keys() & target_rows.keys()
        }

        for document_id, source_association in source_rows.items():
            statement = pg_insert(DocumentEntity).values(
                document_id=document_id,
                entity_id=target.id,
                mention_count=source_association.mention_count,
                context=source_association.context,
            )
            await session.execute(
                statement.on_conflict_do_update(
                    constraint="uq_document_entities",
                    set_={
                        "mention_count": DocumentEntity.mention_count
                        + statement.excluded.mention_count
                    },
                )
            )
        await session.execute(
            sa_delete(DocumentEntity).where(DocumentEntity.entity_id == source.id)
        )
        for alias in aliases:
            if alias.canonical_entity_id == source.id:
                alias.canonical_entity_id = target.id
        for redirected_source in redirected_sources:
            redirected_source.canonical_entity_id = target.id
        source.canonical_entity_id = target.id
        source.retired_at = func.now()
        await session.flush()

        post_documents = await _document_ids_for_entities(session, {target.id})
        impact_documents = pre_documents | post_documents
        await reconcile_document_links(session, impact_documents)
        payload = {
            "source_name": source.name,
            "source_type": source.entity_type,
            "target_name": target.name,
            "target_type": target.entity_type,
            "source_document_mention_counts": source_counts,
            "destination_pre_merge_counts": destination_collisions,
            "affected_document_count": len(source_rows),
            "pre_document_ids": sorted(map(str, pre_documents)),
            "post_document_ids": sorted(map(str, post_documents)),
            "impact_document_ids": sorted(map(str, impact_documents)),
            "flattened_source_entity_ids": [entity.id for entity in redirected_sources],
        }
        session.add(
            EntityCurationEvent(
                operation="merge",
                canonical_entity_id=target.id,
                source_entity_id=source.id,
                payload=payload,
                idempotency_key=idempotency_key,
            )
        )
        await session.flush()
        return EntityCurationResult(
            operation="merge",
            canonical_entity=await _entity_result(session, target),
            source_entity_id=source.id,
            affected_document_count=len(source_rows),
            impact_document_ids=tuple(sorted(impact_documents, key=str)),
        )


async def extract_cross_source_links(
    session: AsyncSession,
    document_id: uuid.UUID,
    text: str,
) -> int:
    """Create resolved cross-source ``references`` links for developer/Slack docs."""
    if not text.strip():
        return 0

    stream_kind = (
        await session.execute(
            select(Stream.kind)
            .join(Document, Document.stream_id == Stream.id)
            .where(Document.id == document_id)
        )
    ).scalar_one_or_none()

    target_sets: list[tuple[StreamKind, list[str]]] = []
    if stream_kind == StreamKind.github:
        target_sets.append((StreamKind.jira, list(dict.fromkeys(_JIRA_KEY_PATTERN.findall(text)))))
    elif stream_kind == StreamKind.jira:
        target_sets.append(
            (StreamKind.github, list(dict.fromkeys(_GITHUB_REF_PATTERN.findall(text))))
        )
    elif stream_kind == StreamKind.slack:
        # Slack raw messages are never passed here. Its persisted summary may
        # deliberately retain explicit Jira/GitHub references only.
        target_sets.extend(
            [
                (StreamKind.jira, list(dict.fromkeys(_JIRA_KEY_PATTERN.findall(text)))),
                (StreamKind.github, list(dict.fromkeys(_GITHUB_REF_PATTERN.findall(text)))),
            ]
        )
    else:
        return 0

    target_sets = [(kind, refs) for kind, refs in target_sets if refs]
    if not target_sets:
        return 0

    all_target_ids: list[uuid.UUID] = []
    targets_by_reference: dict[str, list[uuid.UUID]] = {}
    for target_kind, references in target_sets:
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
        for row in target_rows:
            if row.external_id is None:
                continue
            targets_by_reference.setdefault(row.external_id, []).append(row.id)
            all_target_ids.append(row.id)

    if not all_target_ids:
        return 0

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
    for _target_kind, references in target_sets:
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
        retired = aliased(Entity)
        stmt = (
            select(
                Entity.id,
                Entity.name,
                Entity.entity_type,
                Entity.description,
                Entity.identity_scope,
                func.count(func.distinct(DocumentEntity.document_id)).label("doc_count"),
            )
            .outerjoin(DocumentEntity, DocumentEntity.entity_id == Entity.id)
            .where(Entity.canonical_entity_id.is_(None))
            .group_by(Entity.id)
            .order_by(
                Entity.entity_type,
                func.count(func.distinct(DocumentEntity.document_id)).desc(),
                Entity.name_key,
                Entity.id,
            )
        )
        if query:
            pattern = f"%{entity_name_key(query)}%"
            stmt = stmt.where(
                or_(
                    Entity.name_key.ilike(pattern),
                    exists().where(
                        EntityAlias.canonical_entity_id == Entity.id,
                        EntityAlias.name_key.ilike(pattern),
                    ),
                    exists().where(
                        retired.canonical_entity_id == Entity.id,
                        retired.name_key.ilike(pattern),
                    ),
                )
            )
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
                    identity_scope=r.identity_scope,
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
        resolved = await _resolve_entity_id(session, entity_id)
        if resolved is None:
            return []
        stmt = (
            select(DocumentEntity, Document)
            .join(Document, Document.id == DocumentEntity.document_id)
            .where(DocumentEntity.entity_id == resolved.entity.id)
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
        resolved = await _resolve_entity_id(session, entity_id)
        if resolved is None:
            return None
        entity = resolved.entity
        canonical_id = entity.id

        doc_count = (
            await session.execute(
                select(func.count(DocumentEntity.id)).where(
                    DocumentEntity.entity_id == canonical_id
                )
            )
        ).scalar_one()

        # Documents mentioning this entity.
        doc_stmt = (
            select(DocumentEntity, Document)
            .join(Document, Document.id == DocumentEntity.document_id)
            .where(DocumentEntity.entity_id == canonical_id)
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
                    self_de.c.entity_id == canonical_id,
                    other.c.entity_id != canonical_id,
                    Entity.canonical_entity_id.is_(None),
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

        manual_aliases = (
            (
                await session.execute(
                    select(EntityAlias)
                    .where(EntityAlias.canonical_entity_id == canonical_id)
                    .order_by(EntityAlias.name_key, EntityAlias.id)
                )
            )
            .scalars()
            .all()
        )
        retired_sources = (
            (
                await session.execute(
                    select(Entity)
                    .where(Entity.canonical_entity_id == canonical_id)
                    .order_by(Entity.retired_at, Entity.id)
                )
            )
            .scalars()
            .all()
        )
        history_entity_ids = {canonical_id, *(source.id for source in retired_sources)}
        aliases = [_alias_result(alias) for alias in manual_aliases]
        aliases.extend(
            EntityAliasResult(
                alias_id=None,
                canonical_entity_id=canonical_id,
                name=source.name,
                name_key=source.name_key,
                entity_type=source.entity_type,
                created_at=source.retired_at,
                source_entity_id=source.id,
            )
            for source in retired_sources
        )
        event_rows = (
            (
                await session.execute(
                    select(EntityCurationEvent)
                    .where(
                        or_(
                            EntityCurationEvent.canonical_entity_id.in_(history_entity_ids),
                            EntityCurationEvent.source_entity_id.in_(history_entity_ids),
                        )
                    )
                    .order_by(EntityCurationEvent.created_at, EntityCurationEvent.id)
                )
            )
            .scalars()
            .all()
        )

        return EntityDetail(
            entity=EntityResult(
                entity_id=entity.id,
                name=entity.name,
                entity_type=entity.entity_type,
                description=entity.description,
                document_count=doc_count,
                identity_scope=entity.identity_scope,
            ),
            documents=documents,
            connected_entities=connected,
            resolved_from_entity_id=resolved.resolved_from_entity_id,
            aliases=aliases,
            curation_events=[
                CurationEventResult(
                    event_id=event.id,
                    operation=event.operation,
                    canonical_entity_id=event.canonical_entity_id,
                    source_entity_id=event.source_entity_id,
                    payload=event.payload,
                    created_at=event.created_at,
                )
                for event in event_rows
            ],
        )


async def get_document_entities(document_id: uuid.UUID) -> list[EntityResult]:
    """Get all entities extracted from a document."""
    async with async_session() as session:
        stmt = (
            select(Entity, DocumentEntity.mention_count)
            .join(DocumentEntity, DocumentEntity.entity_id == Entity.id)
            .where(
                DocumentEntity.document_id == document_id,
                Entity.canonical_entity_id.is_(None),
            )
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
                identity_scope=row.Entity.identity_scope,
            )
            for row in rows
        ]


async def get_document_links(
    document_id: uuid.UUID, *, ready_only: bool = False
) -> list[DocumentLink]:
    """Get all typed links for a document (both outgoing and incoming)."""
    async with async_session() as session:
        # Outgoing links
        out_stmt = (
            select(Link, Document)
            .join(Document, Document.id == Link.to_document_id)
            .where(Link.from_document_id == document_id)
            .options(joinedload(Link.to_document))
        )

        # Incoming links
        in_stmt = (
            select(Link, Document)
            .join(Document, Document.id == Link.from_document_id)
            .where(Link.to_document_id == document_id)
        )
        if ready_only:
            source_ready = (
                select(Document.id)
                .where(Document.id == document_id, Document.status == DocumentStatus.ready)
                .correlate(None)
                .exists()
            )
            out_stmt = out_stmt.where(source_ready, Document.status == DocumentStatus.ready)
            in_stmt = in_stmt.where(source_ready, Document.status == DocumentStatus.ready)
        out_rows = (await session.execute(out_stmt)).all()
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
