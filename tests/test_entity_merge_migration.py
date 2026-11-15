"""Migration coverage for entity canonicalization and curation storage."""

import logging
import os
import uuid
from contextlib import contextmanager

import psycopg
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import sql
from sqlalchemy.engine import make_url

from hermione.config import settings
from hermione.models.knowledge import Base

_DEFAULT_TEST_DATABASE_URL = "postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_test"


def _psycopg_url(database_url: str, database: str) -> str:
    return (
        make_url(database_url)
        .set(drivername="postgresql", database=database)
        .render_as_string(hide_password=False)
    )


@contextmanager
def _migration_database():
    base_url = os.environ.get("TEST_DATABASE_URL", _DEFAULT_TEST_DATABASE_URL)
    database_name = f"hermione_migration_{uuid.uuid4().hex[:10]}"
    admin_url = _psycopg_url(base_url, "postgres")
    database_url = (
        make_url(base_url).set(database=database_name).render_as_string(hide_password=False)
    )
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("create database {}").format(sql.Identifier(database_name)))
    try:
        yield database_url, _psycopg_url(base_url, database_name)
    finally:
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(
                """
                select pg_terminate_backend(pid)
                from pg_stat_activity
                where datname = %s and pid <> pg_backend_pid()
                """,
                (database_name,),
            )
            admin.execute(sql.SQL("drop database {}").format(sql.Identifier(database_name)))


@contextmanager
def _alembic_database(database_url: str):
    original_database_url = settings.database_url
    logger_states = {
        name: logger.disabled
        for name, logger in logging.Logger.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
    }
    settings.database_url = database_url
    try:
        yield Config("alembic.ini")
    finally:
        settings.database_url = original_database_url
        for name, disabled in logger_states.items():
            logger = logging.Logger.manager.loggerDict.get(name)
            if isinstance(logger, logging.Logger):
                logger.disabled = disabled


def test_entity_curation_metadata_has_database_constraints_and_indexes():
    entities = Base.metadata.tables["entities"]
    aliases = Base.metadata.tables["entity_aliases"]
    events = Base.metadata.tables["entity_curation_events"]

    assert entities.c.name_key.nullable is False
    assert entities.c.canonical_entity_id.foreign_keys
    active_index = next(
        index for index in entities.indexes if index.name == "uq_entities_active_key"
    )
    assert active_index.unique is True
    assert str(active_index.dialect_options["postgresql"]["where"]) == (
        "canonical_entity_id IS NULL"
    )
    assert any(
        constraint.name == "uq_entity_aliases_name_key_type" for constraint in aliases.constraints
    )
    assert events.c.payload.nullable is False
    assert events.c.idempotency_key.unique is True


def test_entity_curation_tables_are_present_in_metadata():
    table_names = set(Base.metadata.tables)
    assert {"entity_aliases", "entity_curation_events"} <= table_names


def test_entity_merge_migration_reconciles_legacy_duplicates_and_links():
    with (
        _migration_database() as (database_url, sync_url),
        _alembic_database(database_url) as config,
    ):
        command.upgrade(config, "7b8c9d0e1f2a")
        document_ids = [uuid.uuid4() for _ in range(4)]
        with psycopg.connect(sync_url) as connection:
            source_id = connection.execute(
                "select id from sources where name = 'note'"
            ).fetchone()[0]
            for index, document_id in enumerate(document_ids):
                connection.execute(
                    """
                        insert into documents (id, title, content_type, source_id)
                        values (%s, %s, 'text/plain', %s)
                        """,
                    (document_id, f"Migration document {index}", source_id),
                )
            names = [" OpenAI ", "openai", "ＯｐｅｎＡＩ", "Open AI", "Shared topic"]
            entity_ids = [
                connection.execute(
                    """
                        insert into entities (name, entity_type)
                        values (%s, 'organization') returning id
                        """,
                    (name,),
                ).fetchone()[0]
                for name in names
            ]
            first, second, third, distinct, shared = entity_ids
            associations = [
                (document_ids[0], first, 1),
                (document_ids[1], first, 2),
                (document_ids[1], second, 3),
                (document_ids[2], second, 1),
                (document_ids[3], third, 1),
                (document_ids[0], shared, 1),
                (document_ids[2], shared, 1),
                (document_ids[3], distinct, 1),
            ]
            with connection.cursor() as cursor:
                cursor.executemany(
                    """
                        insert into document_entities (document_id, entity_id, mention_count)
                        values (%s, %s, %s)
                        """,
                    associations,
                )
            connection.execute(
                """
                    insert into links (
                        from_document_id, to_document_id, link_type, score, evidence
                    ) values (%s, %s, 'references', 0.75, 'explicit fixture')
                    """,
                (document_ids[0], document_ids[2]),
            )
            connection.commit()

        command.upgrade(config, "head")
        with psycopg.connect(sync_url) as connection:
            rows = connection.execute(
                """
                    select id, name, name_key, canonical_entity_id
                    from entities
                    order by id
                    """
            ).fetchall()
            assert rows[0] == (first, " OpenAI ", "openai", None)
            assert rows[1][2:] == ("openai", first)
            assert rows[2][2:] == ("openai", first)
            assert rows[3][0] == distinct
            assert rows[3][2:] == ("open ai", None)
            overlap = connection.execute(
                """
                    select entity_id, mention_count
                    from document_entities
                    where document_id = %s
                    """,
                (document_ids[1],),
            ).fetchall()
            assert overlap == [(first, 5)]
            assert (
                connection.execute(
                    """
                    select count(*)
                    from entity_curation_events
                    where operation = 'migration_normalization'
                    """
                ).fetchone()[0]
                == 2
            )
            link_rows = connection.execute(
                """
                    select from_document_id, to_document_id, link_type, score, evidence
                    from links
                    order by link_type, from_document_id, to_document_id
                    """
            ).fetchall()
            assert any(
                row[:3] == (document_ids[0], document_ids[2], "references")
                and row[3:] == (0.75, "explicit fixture")
                for row in link_rows
            )
            assert {(row[0], row[1]) for row in link_rows if row[2] == "same-topic"} == {
                (document_ids[0], document_ids[2]),
                (document_ids[2], document_ids[0]),
            }
            index_definition = connection.execute(
                """
                    select indexdef from pg_indexes
                    where tablename = 'entities' and indexname = 'uq_entities_active_key'
                    """
            ).fetchone()[0]
            assert "UNIQUE INDEX" in index_definition
            assert "WHERE (canonical_entity_id IS NULL)" in index_definition

        # Do not downgrade this fixture: normalization has flattened overlapping
        # mention evidence, so operational rollback requires the pre-upgrade backup.


def test_entity_merge_migration_supports_schema_downgrade_before_curation():
    """The schema-only downgrade is safe only while no curation state is relied on."""
    with (
        _migration_database() as (database_url, sync_url),
        _alembic_database(database_url) as config,
    ):
        command.upgrade(config, "head")
        with psycopg.connect(sync_url) as connection:
            assert (
                connection.execute("select count(*) from entity_curation_events").fetchone()[0]
                == 0
            )

        command.downgrade(config, "bf42e13d7a9c")
        with psycopg.connect(sync_url) as connection:
            columns = {
                row[0]
                for row in connection.execute(
                    """
                        select column_name from information_schema.columns
                        where table_name = 'entities'
                        """
                )
            }
            assert {"name_key", "canonical_entity_id", "retired_at"}.isdisjoint(columns)
            tables = {
                row[0]
                for row in connection.execute(
                    """
                        select table_name from information_schema.tables
                        where table_schema = 'public'
                        """
                )
            }
            assert {"entity_aliases", "entity_curation_events"}.isdisjoint(tables)
            assert (
                connection.execute("select version_num from alembic_version").fetchone()[0]
                == "bf42e13d7a9c"
            )


def test_entity_merge_migration_supports_fresh_database_upgrade():
    with _migration_database() as (database_url, sync_url):
        with _alembic_database(database_url) as config:
            command.upgrade(config, "head")
            expected_head = ScriptDirectory.from_config(config).get_current_head()
        with psycopg.connect(sync_url) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    """
                    select table_name from information_schema.tables
                    where table_schema = 'public'
                    """
                )
            }
            assert {"entities", "entity_aliases", "entity_curation_events"} <= tables
            assert (
                connection.execute("select version_num from alembic_version").fetchone()[0]
                == expected_head
            )
