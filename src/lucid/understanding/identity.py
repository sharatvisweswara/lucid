"""Resolve only curated identities; otherwise create document-local name clusters."""

import json

from sqlalchemy import delete, select

from lucid.graph.names import entity_name_key
from lucid.graph.service import (
    _advisory_name_locks,
    delete_orphan_entities,
    document_entity_impact_set,
    reconcile_processed_document_links,
)
from lucid.models.knowledge import DocumentEntity, Entity, EntityAlias, EntityCurationEvent


async def publish_mentions(session, document_id, report, generation):
    """Caller owns document/publication locks; no model/provider call occurs here."""
    old_keys = (
        await session.execute(
            select(Entity.id, Entity.entity_type, Entity.name_key)
            .join(DocumentEntity, DocumentEntity.entity_id == Entity.id)
            .where(DocumentEntity.document_id == document_id)
        )
    ).all()
    keys = {(kind, key) for _, kind, key in old_keys} | {
        (item["type"], entity_name_key(item["name"])) for item in report.get("mentions", [])
    }
    await _advisory_name_locks(session, keys)
    impacted = await document_entity_impact_set(session, document_id)
    await session.execute(delete(DocumentEntity).where(DocumentEntity.document_id == document_id))
    groups = {}
    for mention in report.get("mentions", []):
        key = entity_name_key(mention["name"])
        kind = mention["type"]
        target = await session.scalar(
            select(Entity)
            .join(EntityAlias, EntityAlias.canonical_entity_id == Entity.id)
            .where(
                EntityAlias.name_key == key,
                EntityAlias.entity_type == kind,
                Entity.canonical_entity_id.is_(None),
            )
        )
        if target is None:
            # A canonical name explicitly curated by the user may also be reused.
            curated = (
                await session.scalars(
                    select(Entity)
                    .where(
                        Entity.name_key == key,
                        Entity.entity_type == kind,
                        Entity.canonical_entity_id.is_(None),
                        select(EntityCurationEvent.id)
                        .where(EntityCurationEvent.canonical_entity_id == Entity.id)
                        .exists(),
                    )
                    .order_by(Entity.id)
                    .limit(2)
                )
            ).all()
            target = curated[0] if len(curated) == 1 else None
        status = "curated" if target is not None else "document_local"
        if target is None:
            scope = f"document:{document_id}"
            target = await session.scalar(
                select(Entity).where(
                    Entity.name_key == key,
                    Entity.entity_type == kind,
                    Entity.identity_scope == scope,
                    Entity.canonical_entity_id.is_(None),
                )
            )
            if target is None:
                target = Entity(
                    name=mention["name"], name_key=key, entity_type=kind, identity_scope=scope
                )
                session.add(target)
                await session.flush()
        mention["identity"] = {"status": status, "entity_id": target.id}
        groups.setdefault(target.id, []).append(mention)
    for entity_id, mentions in groups.items():
        spans = {
            tuple(item["source_span"]) if item.get("source_span") else item["object_id"]
            for item in mentions
        }
        session.add(
            DocumentEntity(
                document_id=document_id,
                entity_id=entity_id,
                mention_count=len(spans),
                context=json.dumps(
                    {
                        "generation": generation,
                        "origin": "user_and_source_mentions"
                        if any(item.get("origin") == "user_assertion" for item in mentions)
                        else "validated_source_mentions",
                        "mentions": mentions,
                    }
                ),
            )
        )
    await session.flush()
    await delete_orphan_entities(session, candidates=[ident for ident, _, _ in old_keys])
    await reconcile_processed_document_links(session, document_id, impacted)
