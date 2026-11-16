"""Backend migration entrypoint (console script: ``hermione-migrate``).

Applies the relational schema with Alembic (which also seeds the source-type
lookup rows) and then installs procrastinate's task-queue schema. Both steps
are idempotent, so the backend container can run this on every start. This is a
backend operation, not a client command.
"""

import asyncio

import psycopg
from alembic import command
from alembic.config import Config

from hermione.config import settings
from hermione.logging import setup_logging


def _apply_relational_schema() -> None:
    """Run all pending Alembic migrations up to head."""
    command.upgrade(Config("alembic.ini"), "head")


def _apply_queue_schema() -> None:
    """Install procrastinate's task-queue schema if it is not already present."""
    from hermione.workers import app

    raw = settings.database_url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(raw) as conn:
        existing = conn.execute("select to_regclass('procrastinate_jobs')").fetchone()[0]

    async def _apply() -> None:
        async with app.open_async():
            await app.schema_manager.apply_schema_async()

    if existing is None:
        asyncio.run(_apply())

    from hermione.activity.native import NATIVE_SQL

    with psycopg.connect(raw) as conn:
        conn.execute(NATIVE_SQL)


def main() -> None:
    """Apply the relational schema then the task-queue schema, idempotently."""
    setup_logging()
    _apply_relational_schema()
    _apply_queue_schema()


if __name__ == "__main__":
    main()
