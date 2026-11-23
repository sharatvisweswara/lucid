"""Cross-process model admission using transaction-free advisory locks."""

import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar

from sqlalchemy import text

# Shared by backend and worker processes using the same application database.
_MODEL_LOCK = 0x4845524D01
_PRIORITY_LOCK = 0x4845524D02
_owner: ContextVar[asyncio.Lock | None] = ContextVar("model_admission_owner", default=None)


@asynccontextmanager
async def model_slot(*, interactive: bool = False, timeout: float = 30):
    from hermione.config import settings
    from hermione.db import engine

    if not settings.understanding_enabled:
        yield
        return
    inherited = _owner.get()
    if inherited is not None:
        # Tool-side model calls within a chat turn share its reservation, but
        # parallel tool tasks must still serialize their actual model calls.
        async with inherited:
            yield
        return
    async with engine.connect() as connection:
        connection = await connection.execution_options(isolation_level="AUTOCOMMIT")
        main = priority = False
        token = None
        try:
            async with asyncio.timeout(timeout):
                if interactive:
                    await connection.execute(
                        text("SELECT pg_advisory_lock_shared(:key)"), {"key": _PRIORITY_LOCK}
                    )
                    priority = True
                while not main:
                    if not interactive:
                        priority = bool(
                            await connection.scalar(
                                text("SELECT pg_try_advisory_lock(:key)"), {"key": _PRIORITY_LOCK}
                            )
                        )
                    if priority:
                        main = bool(
                            await connection.scalar(
                                text("SELECT pg_try_advisory_lock(:key)"), {"key": _MODEL_LOCK}
                            )
                        )
                    if priority and not interactive:
                        await connection.execute(
                            text("SELECT pg_advisory_unlock(:key)"), {"key": _PRIORITY_LOCK}
                        )
                        priority = False
                    if not main:
                        await asyncio.sleep(0.1)
            token = _owner.set(asyncio.Lock())
            yield
        finally:
            if token is not None:
                _owner.reset(token)
            # Never return a pooled connection with session-level locks held.
            try:
                async with asyncio.timeout(2):
                    if main:
                        await asyncio.shield(
                            connection.execute(
                                text("SELECT pg_advisory_unlock(:key)"), {"key": _MODEL_LOCK}
                            )
                        )
                    if priority:
                        function = (
                            "pg_advisory_unlock_shared" if interactive else "pg_advisory_unlock"
                        )
                        await asyncio.shield(
                            connection.execute(
                                text(f"SELECT {function}(:key)"), {"key": _PRIORITY_LOCK}
                            )
                        )
            except BaseException:
                await connection.invalidate()
                raise
