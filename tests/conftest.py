import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from hermione.config import settings
from hermione.models.knowledge import Base

_TEST_DB_URL = settings.database_url.rsplit("/", 1)[0] + "/hermione_test"


@pytest.fixture(autouse=True, scope="session")
async def _setup_test_db():
    """Create a separate test database, run tables, tear down after."""
    admin_engine = create_async_engine(settings.database_url, isolation_level="AUTOCOMMIT")
    async with admin_engine.connect() as conn:
        await conn.execute(text("drop database if exists hermione_test"))
        await conn.execute(text("create database hermione_test"))
    await admin_engine.dispose()

    test_engine = create_async_engine(_TEST_DB_URL)
    async with test_engine.begin() as conn:
        await conn.execute(text("create extension if not exists vector"))
        await conn.run_sync(Base.metadata.create_all)
    await test_engine.dispose()

    # patch the app's session factory to use the test database
    import hermione.db as db_mod

    db_mod.engine = create_async_engine(_TEST_DB_URL)
    db_mod.async_session = db_mod.async_sessionmaker(
        db_mod.engine, class_=db_mod.AsyncSession, expire_on_commit=False
    )

    yield

    await db_mod.engine.dispose()

    admin_engine = create_async_engine(settings.database_url, isolation_level="AUTOCOMMIT")
    async with admin_engine.connect() as conn:
        await conn.execute(text("drop database if exists hermione_test"))
    await admin_engine.dispose()


@pytest.fixture(autouse=True)
async def _clean_tables():
    """Truncate all tables between tests so they don't leak state."""
    yield
    import hermione.db as db_mod

    async with db_mod.engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())
