"""Local-only browser fixture for source setup; never connects to providers/models.

Run from the repo root with the dedicated DATABASE_URL and uvicorn, as described
in docs/guides/source-setup.md. The real API, encrypted store, native queue,
worker dispatch and selective IMAP poller run; provider I/O and indexing are doubles.
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy import text
from sqlalchemy.engine import make_url

from hermione.config import settings

url = make_url(settings.database_url)
if (url.host, url.port, url.database) != ("127.0.0.1", 19432, "hermione_source_connection_test"):
    raise RuntimeError(
        "This fixture requires the dedicated loopback source-connection test database"
    )

# Reuse the established selective-capture protocol double, not real IMAP traffic.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from hermione.api.app import app  # noqa: E402
from hermione.db import async_session, engine  # noqa: E402
from hermione.ingest.streams import imap  # noqa: E402
from hermione.models.knowledge import Base  # noqa: E402
from hermione.streams import service  # noqa: E402
from hermione.workers import app as queue  # noqa: E402
from test_selective_email_e2e import (  # noqa: E402
    FakeMailbox,
    StatefulFakeImap,
    _fake_indexer,
    _message,
)

connections = []
indexed = []
worker_task = None


class FixtureImap(StatefulFakeImap):
    def __init__(self, **kwargs):
        super().__init__(
            {
                "INBOX": FakeMailbox(
                    101,
                    [
                        _message(1, "<skipped@fixture.invalid>"),
                        _message(2, "<starred@fixture.invalid>", "\\Flagged"),
                    ],
                )
            }
        )
        self.protocol = SimpleNamespace(transport=Mock())
        self._client_task = asyncio.create_task(asyncio.sleep(3600))
        connections.append(self)

    async def wait_hello_from_server(self):
        await asyncio.sleep(2)

    async def login(self, username, password):
        return SimpleNamespace(result="NO" if password == "bad" else "OK")

    async def examine(self, mailbox):
        return SimpleNamespace(result="OK" if mailbox.strip('"') == "INBOX" else "NO")

    async def uid(self, *args):
        await asyncio.sleep(2)
        return await super().uid(*args)

    async def logout(self):
        await imap.close_imap(self)
        return SimpleNamespace(result="OK")


def public_fixture_only(host):
    if host != "imap.fixture.invalid":
        raise ValueError("Only the named fixture host is available")


async def index_fixture(*args):
    return await _fake_indexer(indexed, *args)


# These overrides exist only in this explicit fixture process.
import aioimaplib  # noqa: E402

aioimaplib.IMAP4_SSL = FixtureImap
imap._assert_public_host = public_fixture_only
service.ingest_stream_item = index_fixture


@app.post("/fixture/start-sync")
async def start_sync():
    global worker_task
    if worker_task is None or worker_task.done():
        worker_task = asyncio.create_task(
            queue.run_worker_async(
                queues=["poll"],
                wait=False,
                concurrency=1,
                delete_jobs="always",
            )
        )
    return {"started": True}


@app.get("/fixture/evidence")
async def evidence():
    return {
        "body_fetches": sum(c.body_fetches for c in connections),
        "indexed_count": len(indexed),
        "validation_connections_closed": all(
            c.protocol.transport.close.called for c in connections
        ),
    }


async def prepare():
    """Install schema only in the named disposable DB; never reset an existing DB."""
    async with engine.begin() as connection:
        await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await connection.run_sync(Base.metadata.create_all)
        exists = await connection.scalar(text("SELECT to_regclass('procrastinate_jobs')"))
    if not exists:
        async with queue.open_async():
            await queue.schema_manager.apply_schema_async()
    async with async_session() as session:
        if await session.scalar(text("SELECT count(*) FROM streams")):
            raise RuntimeError(
                "Fixture database already has streams; use only an empty dedicated DB"
            )


if __name__ == "__main__":
    asyncio.run(prepare())
