from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from hermione.config import settings

engine = create_async_engine(settings.database_url)
_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def async_session():
    """Return an async session. Delegates to _factory so tests can patch _factory."""
    return _factory()
