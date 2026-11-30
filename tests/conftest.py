import os
import re

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

# The suite uses only explicit test settings, never a personal checkout dotenv.
os.environ["LUCID_ENV_FILE"] = os.devnull

from lucid.config import settings  # noqa: E402
from lucid.models.knowledge import Base  # noqa: E402

_DEFAULT_TEST_DATABASE_URL = "postgresql+psycopg://lucid:lucid@127.0.0.1:19432/lucid_test"
# Configure before test-module imports create shared DB engines/queue apps.
# TEST_DATABASE_URL is the sole test target; DATABASE_URL must not be required.
if os.environ.get("TEST_DATABASE_URL"):
    settings.database_url = os.environ["TEST_DATABASE_URL"]

_SAFE_DATABASE_NAME = re.compile(r"^[A-Za-z0-9_]+$")


def _test_database_url() -> str:
    return os.environ.get("TEST_DATABASE_URL", _DEFAULT_TEST_DATABASE_URL)


def _database_url_for(database_url: str, database: str) -> str:
    url = make_url(database_url)
    return url.set(database=database).render_as_string(hide_password=False)


def _database_name(database_url: str) -> str:
    url = make_url(database_url)
    if not url.database or not _SAFE_DATABASE_NAME.fullmatch(url.database):
        raise RuntimeError("TEST_DATABASE_URL must point at a simple named Postgres database.")
    if url.database != "lucid_test":
        raise RuntimeError("TEST_DATABASE_URL must select the disposable lucid_test database.")
    return url.database


async def _recreate_database(admin_url: str, database_name: str) -> None:
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text(
                    """
                    select pg_terminate_backend(pid)
                    from pg_stat_activity
                    where datname = :database_name
                      and pid <> pg_backend_pid()
                    """
                ),
                {"database_name": database_name},
            )
            await conn.execute(text(f'drop database if exists "{database_name}"'))
            await conn.execute(text(f'create database "{database_name}"'))
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True, scope="session")
async def _setup_test_db():
    """Create a fresh Postgres test database for the session."""
    original_database_url = settings.database_url
    test_db_url = _test_database_url()
    admin_url = _database_url_for(test_db_url, "postgres")
    database_name = _database_name(test_db_url)

    try:
        await _recreate_database(admin_url, database_name)
    except Exception:  # pragma: no cover - environment-dependent
        raise RuntimeError(
            "Test database is unavailable. Start Docker Postgres with `task db:up` "
            "or set TEST_DATABASE_URL to an isolated test instance."
        ) from None

    test_engine = create_async_engine(test_db_url)
    async with test_engine.begin() as conn:
        await conn.execute(text("create extension if not exists vector"))
        await conn.run_sync(Base.metadata.create_all)
    await test_engine.dispose()

    import procrastinate

    queue = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=test_db_url.replace("postgresql+psycopg://", "postgresql://")
        )
    )
    async with queue.open_async():
        await queue.schema_manager.apply_schema_async()

    from lucid.activity.native import NATIVE_SQL

    async with test_engine.begin() as conn:
        await conn.execute(text(NATIVE_SQL))
    await test_engine.dispose()

    import lucid.db as db_mod

    settings.database_url = test_db_url
    db_mod.engine = create_async_engine(test_db_url)
    db_mod._factory = db_mod.async_sessionmaker(
        db_mod.engine, class_=db_mod.AsyncSession, expire_on_commit=False
    )

    yield

    settings.database_url = original_database_url
    await db_mod.engine.dispose()
    await _recreate_database(admin_url, database_name)


@pytest.fixture(autouse=True)
async def _clean_tables():
    """Truncate all tables between tests so they don't leak state."""
    yield

    import lucid.db as db_mod

    async with db_mod.engine.begin() as conn:
        await conn.execute(text("TRUNCATE procrastinate_jobs CASCADE"))
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())


@pytest.fixture(autouse=True)
def synthetic_ollama_metadata(monkeypatch, request):
    """Fake model metadata for ordinary unit tests. Live and wire tests own their transport."""
    from lucid.ingest import policy

    if request.module.__name__.endswith(("test_chat_ollama_e2e", "test_ollama_locality")):
        return

    async def show(cfg):
        return {
            "details": {"format": "gguf"},
            "model_info": {"general.architecture": "fixture", "general.parameter_count": 1},
            "capabilities": ["decision", "completion", "tools"],
            "parameters": "num_ctx 8192",
            "template": '{{ if eq .Role "template" }}{{ else if eq .Role "instructions" }}{{end}}',
        }

    monkeypatch.setattr(policy, "_ollama_show", show)


@pytest.fixture
def finish_understanding(monkeypatch):
    """Run the actual required job against deterministic synthetic model responses."""
    from unittest.mock import AsyncMock

    from lucid.db import async_session
    from lucid.llm import SummaryResult
    from lucid.models.knowledge import Document
    from lucid.understanding.service import process_understanding
    from tests.test_understanding import RuntimeDouble

    monkeypatch.setattr(
        "lucid.llm.summarize", AsyncMock(return_value=SummaryResult("Test summary.", None))
    )

    async def finish(document_id, runtime=None):
        async with async_session() as session:
            document = await session.get(Document, document_id)
            run_id = document.ingestion_understanding_run_id
            assert run_id is not None
        await process_understanding(run_id, runtime=runtime or RuntimeDouble())
        async with async_session() as session:
            return (await session.get(Document, document_id)).status

    return finish
