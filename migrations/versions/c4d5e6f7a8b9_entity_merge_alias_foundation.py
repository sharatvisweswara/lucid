"""entity merge and alias backend foundation

Revision ID: c4d5e6f7a8b9
Revises: bf42e13d7a9c
Create Date: 2026-08-11 00:00:00.000000
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from hermione.graph.names import entity_name_key

revision: str = "c4d5e6f7a8b9"
down_revision: str | Sequence[str] | None = "bf42e13d7a9c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _document_counts(bind, entity_id: int) -> dict[str, int]:
    rows = bind.execute(
        sa.text(
            """
            select document_id, mention_count
            from document_entities
            where entity_id = :entity_id
            order by document_id
            """
        ),
        {"entity_id": entity_id},
    )
    return {str(row.document_id): row.mention_count for row in rows}


def _impact_documents(bind, entity_ids: list[int]) -> list[str]:
    rows = bind.execute(
        sa.text(
            """
            select distinct document_id
            from document_entities
            where entity_id = any(:entity_ids)
            order by document_id
            """
        ),
        {"entity_ids": entity_ids},
    )
    return [str(row.document_id) for row in rows]


def _record_normalization_event(
    bind,
    *,
    source_id: int,
    canonical_id: int,
    payload: dict,
) -> None:
    event_table = sa.table(
        "entity_curation_events",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("operation", sa.String()),
        sa.column("canonical_entity_id", sa.Integer()),
        sa.column("source_entity_id", sa.Integer()),
        sa.column("payload", postgresql.JSONB()),
    )
    bind.execute(
        event_table.insert().values(
            id=uuid.uuid4(),
            operation="migration_normalization",
            canonical_entity_id=canonical_id,
            source_entity_id=source_id,
            payload=payload,
        )
    )


def _reconcile_same_topic_links(bind) -> None:
    bind.execute(sa.text("delete from links where link_type = 'same-topic'"))
    bind.execute(
        sa.text(
            """
            with document_totals as (
                select document_id, count(*)::integer as total
                from document_entities
                group by document_id
            ), shared_overlaps as (
                select
                    source.document_id as from_document_id,
                    destination.document_id as to_document_id,
                    count(*)::integer as shared
                from document_entities source
                join document_entities destination
                  on destination.entity_id = source.entity_id
                 and destination.document_id <> source.document_id
                group by source.document_id, destination.document_id
                having count(*) >= 2
            )
            insert into links (
                from_document_id,
                to_document_id,
                link_type,
                score,
                evidence
            )
            select
                shared_overlaps.from_document_id,
                shared_overlaps.to_document_id,
                'same-topic',
                round(
                    shared_overlaps.shared::numeric / document_totals.total,
                    4
                )::double precision,
                'Shares ' || shared_overlaps.shared || ' of '
                    || document_totals.total || ' entities'
            from shared_overlaps
            join document_totals
              on document_totals.document_id = shared_overlaps.from_document_id
            order by shared_overlaps.from_document_id, shared_overlaps.to_document_id
            """
        )
    )


def _assert_resolution_key_integrity(bind) -> None:
    duplicate = bind.execute(
        sa.text(
            """
            select name_key, entity_type
            from entities
            where canonical_entity_id is null
            group by name_key, entity_type
            having count(*) > 1
            limit 1
            """
        )
    ).first()
    if duplicate is not None:
        raise RuntimeError(f"active entity key collision remains after migration: {duplicate}")

    invalid_alias = bind.execute(
        sa.text(
            """
            select aliases.id
            from entity_aliases aliases
            join entities canonical on canonical.id = aliases.canonical_entity_id
            where canonical.canonical_entity_id is not null
               or canonical.entity_type <> aliases.entity_type
               or exists (
                    select 1 from entities owner
                    where owner.name_key = aliases.name_key
                      and owner.entity_type = aliases.entity_type
                      and (
                        owner.canonical_entity_id is null
                        or owner.canonical_entity_id <> aliases.canonical_entity_id
                      )
               )
            limit 1
            """
        )
    ).first()
    if invalid_alias is not None:
        raise RuntimeError(f"alias ownership collision remains after migration: {invalid_alias}")

    redirect_chain = bind.execute(
        sa.text(
            """
            select source.id
            from entities source
            join entities target on target.id = source.canonical_entity_id
            where target.canonical_entity_id is not null
            limit 1
            """
        )
    ).first()
    if redirect_chain is not None:
        raise RuntimeError(f"entity redirect chain remains after migration: {redirect_chain}")


def upgrade() -> None:
    bind = op.get_bind()

    op.add_column("entities", sa.Column("name_key", sa.Text(), nullable=True))
    op.add_column("entities", sa.Column("canonical_entity_id", sa.Integer(), nullable=True))
    op.add_column(
        "entities",
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_entities_canonical_entity_id_entities",
        "entities",
        "entities",
        ["canonical_entity_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_entities_canonical_entity_id",
        "entities",
        ["canonical_entity_id"],
    )

    op.create_table(
        "entity_aliases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("canonical_entity_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("name_key", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["canonical_entity_id"],
            ["entities.id"],
            name="fk_entity_aliases_canonical_entity_id_entities",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "name_key",
            "entity_type",
            name="uq_entity_aliases_name_key_type",
        ),
    )
    op.create_index(
        "ix_entity_aliases_canonical_entity_id",
        "entity_aliases",
        ["canonical_entity_id"],
    )

    op.create_table(
        "entity_curation_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation", sa.String(length=32), nullable=False),
        sa.Column("canonical_entity_id", sa.Integer(), nullable=True),
        sa.Column("source_entity_id", sa.Integer(), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "operation in ('merge', 'alias_added', 'alias_removed', 'migration_normalization')",
            name="ck_entity_curation_events_operation",
        ),
        sa.ForeignKeyConstraint(
            ["canonical_entity_id"],
            ["entities.id"],
            name="fk_entity_curation_events_canonical_entity_id_entities",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_entity_id"],
            ["entities.id"],
            name="fk_entity_curation_events_source_entity_id_entities",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_entity_curation_events_idempotency_key",
        ),
    )
    op.create_index(
        "ix_entity_curation_events_canonical",
        "entity_curation_events",
        ["canonical_entity_id"],
    )
    op.create_index(
        "ix_entity_curation_events_source",
        "entity_curation_events",
        ["source_entity_id"],
    )

    rows = bind.execute(
        sa.text(
            """
            select
                entities.id,
                entities.name,
                entities.entity_type,
                count(distinct document_entities.document_id)::integer as document_count
            from entities
            left join document_entities on document_entities.entity_id = entities.id
            group by entities.id, entities.name, entities.entity_type
            order by entities.id
            """
        )
    ).mappings()
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        key = entity_name_key(row["name"])
        bind.execute(
            sa.text("update entities set name_key = :name_key where id = :entity_id"),
            {"name_key": key, "entity_id": row["id"]},
        )
        grouped[(key, row["entity_type"])].append(dict(row))

    for (name_key, entity_type), candidates in sorted(grouped.items()):
        if len(candidates) == 1:
            continue
        candidates.sort(key=lambda row: (-row["document_count"], row["id"]))
        canonical = candidates[0]
        for source in candidates[1:]:
            source_counts = _document_counts(bind, source["id"])
            destination_counts = _document_counts(bind, canonical["id"])
            colliding_counts = {
                document_id: destination_counts[document_id]
                for document_id in source_counts.keys() & destination_counts.keys()
            }
            pre_documents = _impact_documents(bind, [source["id"], canonical["id"]])
            bind.execute(
                sa.text(
                    """
                    insert into document_entities (
                        document_id,
                        entity_id,
                        mention_count,
                        context,
                        created_at
                    )
                    select
                        document_id,
                        :canonical_id,
                        mention_count,
                        context,
                        created_at
                    from document_entities
                    where entity_id = :source_id
                    on conflict (document_id, entity_id) do update
                    set mention_count = (
                        document_entities.mention_count + excluded.mention_count
                    )
                    """
                ),
                {"source_id": source["id"], "canonical_id": canonical["id"]},
            )
            bind.execute(
                sa.text("delete from document_entities where entity_id = :source_id"),
                {"source_id": source["id"]},
            )
            bind.execute(
                sa.text(
                    """
                    update entities
                    set canonical_entity_id = :canonical_id,
                        retired_at = now()
                    where id = :source_id
                    """
                ),
                {"source_id": source["id"], "canonical_id": canonical["id"]},
            )
            post_documents = _impact_documents(bind, [canonical["id"]])
            impact_documents = sorted(set(pre_documents) | set(post_documents))
            _record_normalization_event(
                bind,
                source_id=source["id"],
                canonical_id=canonical["id"],
                payload={
                    "name_key": name_key,
                    "entity_type": entity_type,
                    "source_name": source["name"],
                    "target_name": canonical["name"],
                    "source_document_mention_counts": source_counts,
                    "destination_pre_merge_counts": colliding_counts,
                    "affected_document_count": len(source_counts),
                    "pre_document_ids": pre_documents,
                    "post_document_ids": post_documents,
                    "impact_document_ids": impact_documents,
                },
            )

    op.alter_column("entities", "name_key", nullable=False)
    op.drop_constraint("uq_entities_name_type", "entities", type_="unique")
    op.create_index(
        "uq_entities_active_key",
        "entities",
        ["name_key", "entity_type"],
        unique=True,
        postgresql_where=sa.text("canonical_entity_id IS NULL"),
    )

    _reconcile_same_topic_links(bind)
    _assert_resolution_key_integrity(bind)


def downgrade() -> None:
    # Safety policy: this schema-only downgrade is for an unused curation
    # rollout. After normalization or real curation, restore the pre-upgrade
    # backup instead; flattened mention evidence and dropped audit state cannot
    # reconstruct user intent. See docs/guides/backend-deployment.md.
    op.drop_index("uq_entities_active_key", table_name="entities")
    op.create_unique_constraint(
        "uq_entities_name_type",
        "entities",
        ["name", "entity_type"],
    )
    op.drop_index("ix_entity_curation_events_source", table_name="entity_curation_events")
    op.drop_index("ix_entity_curation_events_canonical", table_name="entity_curation_events")
    op.drop_table("entity_curation_events")
    op.drop_index("ix_entity_aliases_canonical_entity_id", table_name="entity_aliases")
    op.drop_table("entity_aliases")
    op.drop_index("ix_entities_canonical_entity_id", table_name="entities")
    op.drop_constraint(
        "fk_entities_canonical_entity_id_entities",
        "entities",
        type_="foreignkey",
    )
    op.drop_column("entities", "retired_at")
    op.drop_column("entities", "canonical_entity_id")
    op.drop_column("entities", "name_key")
