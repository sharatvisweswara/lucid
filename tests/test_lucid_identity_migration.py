"""Synthetic old-install and fresh-install coverage for the Lucid identity migration."""

import asyncio
import uuid

import procrastinate
import psycopg
import pytest
from alembic import command
from sqlalchemy.exc import IntegrityError

from lucid.activity.native import NATIVE_SQL
from tests.test_entity_merge_migration import _alembic_database, _migration_database

_OLD_TASK = "hermione.workers.streams.scheduler_tick"
_NEW_TASK = "lucid.workers.streams.scheduler_tick"


def _install_queue(sync_url):
    async def install():
        app = procrastinate.App(connector=procrastinate.PsycopgConnector(conninfo=sync_url))
        async with app.open_async():
            await app.schema_manager.apply_schema_async()

    asyncio.run(install())


def _native_objects(connection, prefix):
    return (
        connection.execute(
            "select proname from pg_proc where proname like %s order by 1",
            (prefix + "_activity_%",),
        ).fetchall(),
        connection.execute(
            "select tgname from pg_trigger where tgname like %s order by 1",
            (prefix + "_activity_%",),
        ).fetchall(),
    )


def _make_old_install(config, sync_url):
    command.upgrade(config, "c5e8f2a9b3d6")
    _install_queue(sync_url)
    with psycopg.connect(sync_url) as conn:
        conn.execute("DROP TRIGGER lucid_activity_identifier ON activity_events")
        conn.execute("DROP TRIGGER lucid_activity_projection ON activity_events")
        for name in ("allocate_id", "project_run", "queue_event"):
            conn.execute(f"DROP FUNCTION lucid_activity_{name}()")
        conn.execute(NATIVE_SQL.replace("lucid_activity_", "hermione_activity_"))


def test_old_identity_upgrade_preserves_jobs_periodic_state_and_corpus():
    with (
        _migration_database() as (database_url, sync_url),
        _alembic_database(database_url) as config,
    ):
        _make_old_install(config, sync_url)
        document_id, secret_id = uuid.uuid4(), uuid.uuid4()
        with psycopg.connect(sync_url) as conn:
            conn.execute(
                """insert into documents (id, title, content_type, source_id, raw_content)
                select %s, 'Preserved source', 'text/plain', id, %s
                from sources where name = 'note'""",
                (document_id, b"Original Hermione source text is not branding to rewrite."),
            )
            conn.execute(
                "insert into encrypted_secrets(id, ciphertext) values (%s, 'opaque-fixture')",
                (secret_id,),
            )
            job_id = conn.execute(
                """insert into procrastinate_jobs
                (task_name, queue_name, args, scheduled_at, queueing_lock)
                values (%s, 'default', '{"source_text":"hermione"}', '2030-01-01Z',
                    'fixture-scheduler') returning id""",
                (_OLD_TASK,),
            ).fetchone()[0]
            periodic_id = conn.execute(
                """insert into procrastinate_periodic_defers
                (task_name, defer_timestamp, job_id, periodic_id)
                values (%s, 1234567890, %s, 'fixture') returning id""",
                (_OLD_TASK, job_id),
            ).fetchone()[0]

        command.upgrade(config, "head")
        command.upgrade(config, "head")
        with psycopg.connect(sync_url) as conn:
            conn.execute(NATIVE_SQL)
            conn.execute(NATIVE_SQL)
            assert _native_objects(conn, "hermione") == ([], [])
            functions, triggers = _native_objects(conn, "lucid")
            assert len(functions) == len(triggers) == 3
            row = conn.execute(
                """select task_name, queue_name, args, extract(year from scheduled_at),
                queueing_lock from procrastinate_jobs where id = %s""",
                (job_id,),
            ).fetchone()
            assert row == (
                _NEW_TASK,
                "default",
                {"source_text": "hermione"},
                2030,
                "fixture-scheduler",
            )
            assert conn.execute(
                """select task_name, defer_timestamp, job_id, periodic_id
                from procrastinate_periodic_defers where id = %s""",
                (periodic_id,),
            ).fetchone() == (_NEW_TASK, 1234567890, job_id, "fixture")
            assert (
                conn.execute(
                    "select raw_content from documents where id = %s", (document_id,)
                ).fetchone()[0]
                == b"Original Hermione source text is not branding to rewrite."
            )
            assert (
                conn.execute(
                    "select ciphertext from encrypted_secrets where id = %s", (secret_id,)
                ).fetchone()[0]
                == "opaque-fixture"
            )
            poll_id = conn.execute(
                """insert into procrastinate_jobs(task_name, queue_name)
                values ('poll_stream', 'poll') returning id"""
            ).fetchone()[0]
            assert (
                conn.execute(
                    "select count(*) from activity_events where job_id = %s", (poll_id,)
                ).fetchone()[0]
                == 1
            )

        command.downgrade(config, "c5e8f2a9b3d6")
        with psycopg.connect(sync_url) as conn:
            assert len(_native_objects(conn, "hermione")[1]) == 3
            assert _native_objects(conn, "lucid") == ([], [])
            assert (
                conn.execute(
                    "select task_name from procrastinate_jobs where id = %s", (job_id,)
                ).fetchone()[0]
                == _OLD_TASK
            )
        command.upgrade(config, "head")
        with psycopg.connect(sync_url) as conn:
            assert _native_objects(conn, "hermione") == ([], [])
            assert len(_native_objects(conn, "lucid")[1]) == 3


def test_fresh_install_before_queue_schema_then_native_install_is_idempotent():
    with (
        _migration_database() as (database_url, sync_url),
        _alembic_database(database_url) as config,
    ):
        command.upgrade(config, "head")
        _install_queue(sync_url)
        with psycopg.connect(sync_url) as conn:
            conn.execute(NATIVE_SQL)
            conn.execute(NATIVE_SQL)
            assert _native_objects(conn, "hermione") == ([], [])
            assert len(_native_objects(conn, "lucid")[0]) == 3
            assert len(_native_objects(conn, "lucid")[1]) == 3


@pytest.mark.parametrize("direction", ["upgrade", "downgrade"])
def test_conflicting_periodic_identity_rolls_back_instead_of_discarding_state(direction):
    with (
        _migration_database() as (database_url, sync_url),
        _alembic_database(database_url) as config,
    ):
        _make_old_install(config, sync_url)
        if direction == "downgrade":
            command.upgrade(config, "d6f9a2c5e8b1")
        initial_task = _OLD_TASK if direction == "upgrade" else _NEW_TASK
        initial_prefix = initial_task.split(".")[0]
        absent_prefix = "lucid" if direction == "upgrade" else "hermione"
        with psycopg.connect(sync_url) as conn:
            job_id = conn.execute(
                """insert into procrastinate_jobs(task_name, queue_name, args)
                values (%s, 'default', '{"fixture":true}') returning id""",
                (initial_task,),
            ).fetchone()[0]
            for task_name in (_OLD_TASK, _NEW_TASK):
                conn.execute(
                    """insert into procrastinate_periodic_defers
                    (task_name, defer_timestamp) values (%s, 1234567890)""",
                    (task_name,),
                )
        with pytest.raises(IntegrityError):
            if direction == "upgrade":
                command.upgrade(config, "head")
            else:
                command.downgrade(config, "c5e8f2a9b3d6")
        with psycopg.connect(sync_url) as conn:
            assert len(_native_objects(conn, initial_prefix)[1]) == 3
            assert _native_objects(conn, absent_prefix) == ([], [])
            assert conn.execute(
                "select task_name, args from procrastinate_jobs where id = %s", (job_id,)
            ).fetchone() == (initial_task, {"fixture": True})
            assert (
                conn.execute("select count(*) from procrastinate_periodic_defers").fetchone()[0]
                == 2
            )
            assert conn.execute("select version_num from alembic_version").fetchone()[0] == (
                "c5e8f2a9b3d6" if direction == "upgrade" else "d6f9a2c5e8b1"
            )


def test_downgrade_removes_both_activity_prefixes_before_reupgrade():
    with (
        _migration_database() as (database_url, sync_url),
        _alembic_database(database_url) as config,
    ):
        command.upgrade(config, "head")
        _install_queue(sync_url)
        with psycopg.connect(sync_url) as conn:
            conn.execute(NATIVE_SQL)
        # Cross both the identity revision and the original Activity revision.
        command.downgrade(config, "a6c8d0e2f4b6-1")
        with psycopg.connect(sync_url) as conn:
            assert _native_objects(conn, "hermione") == ([], [])
            assert _native_objects(conn, "lucid") == ([], [])
            assert conn.execute("select to_regclass('activity_events')").fetchone()[0] is None
        command.upgrade(config, "head")
        with psycopg.connect(sync_url) as conn:
            conn.execute(NATIVE_SQL)
            assert _native_objects(conn, "hermione") == ([], [])
            assert len(_native_objects(conn, "lucid")[1]) == 3


async def test_preserved_policy_uuid_is_opaque_across_namespace_change(monkeypatch):
    from types import SimpleNamespace

    from sqlalchemy import func, select

    from lucid.associations import policies
    from lucid.associations.service import review
    from lucid.config import settings
    from lucid.db import async_session
    from lucid.models.knowledge import AssociationDecision
    from tests.test_associations import approve, cards, change, decision, document, policy, run

    monkeypatch.setattr(settings, "understanding_enabled", True)
    rules = policies.validate_rules([policy()])
    monkeypatch.setattr(settings, "association_policies", rules)
    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    legacy_keys = []

    def legacy_uuid(namespace, value):
        key = uuid.uuid5(namespace, value.replace("lucid:", _OLD_TASK.split(".")[0] + ":", 1))
        legacy_keys.append(key)
        return key

    # Recreate a pre-cutover confirmation, without replacing its stored UUID.
    with monkeypatch.context() as legacy:
        legacy.setattr(
            policies, "uuid", SimpleNamespace(uuid5=legacy_uuid, NAMESPACE_URL=uuid.NAMESPACE_URL)
        )
        assert await policies.apply_policies(a) == 1
    async with async_session() as session:
        saved = await session.scalar(select(AssociationDecision))
        saved_id, saved_key = saved.id, saved.idempotency_key
    assert saved_key == legacy_keys[0]
    assert await policies.apply_policies(a) == await policies.apply_policies(b) == 0
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(AssociationDecision)) == 1
        assert (await session.get(AssociationDecision, saved_id)).idempotency_key == saved_key

    card = (await cards())[0]
    await review(uuid.UUID(card["id"]), decision(card, "revoke"))
    await change(a, total="$25.00")
    await run(a)
    monkeypatch.setattr(
        settings, "association_policies", policies.validate_rules([policy(revision=2)])
    )
    assert await policies.apply_policies(a) == 0
    async with async_session() as session:
        assert (await session.get(AssociationDecision, saved_id)).idempotency_key == saved_key
        assert await session.scalar(select(func.count()).select_from(AssociationDecision)) == 2
