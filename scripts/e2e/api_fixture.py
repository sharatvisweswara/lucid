"""Explicit local e2e process boundary: real product, synthetic IMAP I/O only.

Never import this module in a deployed API or point it at a personal database.
The standalone harness selects it for both its API and worker processes.
"""

import os
from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy.engine import make_url

# This explicitly selected test process must never consult a checkout dotenv.
os.environ["LUCID_ENV_FILE"] = os.devnull

from lucid.config import settings  # noqa: E402

url = make_url(settings.database_url)
if url.host != "127.0.0.1" or url.database != "lucid_e2e":
    raise RuntimeError("The e2e fixture requires the dedicated loopback lucid_e2e database")

from tests.test_selective_email_e2e import FakeMailbox, StatefulFakeImap  # noqa: E402

from lucid.ingest.streams import imap  # noqa: E402


class FixtureImap(StatefulFakeImap):
    def __init__(self):
        super().__init__({"INBOX": FakeMailbox(101), "Knowledge": FakeMailbox(102)})
        self.protocol = SimpleNamespace(transport=Mock())
        self.tasks = []

    async def examine(self, mailbox):
        return SimpleNamespace(result="OK" if mailbox.strip('"') in self.mailboxes else "NO")


async def connect_fixture(config, password):
    if config.get("host") != "imap.setup.e2e.test" or not password:
        raise PermissionError("Only the synthetic e2e mailbox is available")
    return FixtureImap()


# Keep the product's validation, encryption, persistence and queueing behavior.
# Replace network I/O only in this explicitly selected fixture process.
imap.connect_imap = connect_fixture

from lucid.api.app import app  # noqa: E402, F401

if __name__ == "__main__":
    from lucid.workers.run import main

    main()
