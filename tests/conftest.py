import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from hermione.config import settings
from hermione.launcher import build_database_url, ensure_database, start_postgres, stop_postgres
from hermione.models.knowledge import Base


@pytest.fixture(autouse=True, scope="session")
async def _setup_test_db(tmp_path_factory):
    """Start an embedded Postgres, create a test database, and wire app sessions to it."""
    original_database_url = settings.database_url
    pgdata = tmp_path_factory.mktemp("hermione-test-db") / "pgdata"
    postgres = start_postgres(pgdata)
    ensure_database(postgres, "hermione_test")

    admin_url = build_database_url(postgres, "postgres")
    test_db_url = build_database_url(postgres, "hermione_test")

    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    async with admin_engine.connect() as conn:
        await conn.execute(text("drop database if exists hermione_test"))
        await conn.execute(text("create database hermione_test"))
    await admin_engine.dispose()

    test_engine = create_async_engine(test_db_url)
    async with test_engine.begin() as conn:
        await conn.execute(text("create extension if not exists vector"))
        await conn.run_sync(Base.metadata.create_all)
    await test_engine.dispose()

    # patch the app's session factory to use the test database
    import hermione.db as db_mod

    settings.database_url = test_db_url
    db_mod.engine = create_async_engine(test_db_url)
    db_mod._factory = db_mod.async_sessionmaker(
        db_mod.engine, class_=db_mod.AsyncSession, expire_on_commit=False
    )

    yield

    settings.database_url = original_database_url
    await db_mod.engine.dispose()

    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    async with admin_engine.connect() as conn:
        await conn.execute(text("drop database if exists hermione_test"))
    await admin_engine.dispose()
    stop_postgres(postgres)


@pytest.fixture(autouse=True)
async def _clean_tables():
    """Truncate all tables between tests so they don't leak state."""
    yield
    import hermione.db as db_mod

    async with db_mod.engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())
