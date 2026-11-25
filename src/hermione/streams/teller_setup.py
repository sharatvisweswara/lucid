"""Lucid's bounded desktop browser handoff, adapted to Hermione secrets/queue.

Single-user API process owns transient setup. Restart expires pending flows;
only an activated source and its encrypted enrollment token are durable.
"""

import asyncio
import hashlib
import secrets
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from hermione.config import settings
from hermione.db import async_session
from hermione.ingest.policy import require_processing_policy
from hermione.ingest.streams.teller_client import TellerClient, TellerError, tls_context
from hermione.models.knowledge import EncryptedSecret, Stream, StreamKind, StreamMode
from hermione.secrets import create_encrypted_secret, decrypt_value, encrypt_value
from hermione.streams.queue import enqueue_stream_poll
from hermione.streams.service import create_stream


@dataclass
class Setup:
    id: str
    capability_hash: str
    expires_at: float
    history_start: str
    application_id: str
    environment: str
    repair_stream_id: str | None = None
    enrollment_id: str | None = None
    status: str = "pending"
    encrypted_token: str | None = field(default=None, repr=False)
    accounts: list[dict] = field(default_factory=list)
    stream_id: str | None = None


class TellerSetups:
    def __init__(self):
        self.records: dict[str, Setup] = {}
        self.lock = asyncio.Lock()

    def _live(self, record):
        if (
            record
            and record.status not in {"completed", "failed", "cancelled", "expired"}
            and record.expires_at <= time.monotonic()
        ):
            record.status, record.encrypted_token = "expired", None
        return record

    async def create(self, history_start, repair_stream_id=None):
        require_processing_policy({"processing_policy": "local_only"})
        tls_context()
        enrollment_id = None
        if repair_stream_id:
            async with async_session() as session:
                stream = await session.get(Stream, uuid.UUID(str(repair_stream_id)))
                if not stream or stream.kind != StreamKind.teller:
                    raise TellerError("invalid_selection")
                config = stream.config or {}
                if (
                    config.get("application_id") != settings.teller_application_id
                    or config.get("environment") != settings.teller_environment
                ):
                    raise TellerError("configuration_changed")
                enrollment_id = config["enrollment_id"]
        async with self.lock:
            for row in self.records.values():
                if self._live(row).status in {"pending", "select_accounts"}:
                    row.status, row.encrypted_token = "cancelled", None
            while len(self.records) >= 32:
                self.records.pop(next(iter(self.records)))
            capability = secrets.token_urlsafe(32)
            record = Setup(
                secrets.token_urlsafe(16),
                hashlib.sha256(capability.encode()).hexdigest(),
                time.monotonic() + 300,
                history_start,
                settings.teller_application_id,
                settings.teller_environment,
            )
            self.records[record.id] = record
            record.repair_stream_id = str(repair_stream_id) if repair_stream_id else None
            record.enrollment_id = enrollment_id
            return record, capability

    async def get(self, setup_id):
        async with self.lock:
            return self._live(self.records.get(setup_id))

    async def by_capability(self, capability):
        if not isinstance(capability, str) or not 32 <= len(capability) <= 128:
            return None
        digest = hashlib.sha256(capability.encode()).hexdigest()
        async with self.lock:
            return self._live(
                next(
                    (
                        r
                        for r in self.records.values()
                        if secrets.compare_digest(r.capability_hash, digest)
                    ),
                    None,
                )
            )

    async def complete(self, capability, token):
        record = await self.by_capability(capability)
        async with self.lock:
            if not record or record.status != "pending":
                raise TellerError("setup_expired")
            record.status = "discovering"
        try:
            async with asyncio.timeout(30):
                if (
                    record.application_id != settings.teller_application_id
                    or record.environment != settings.teller_environment
                ):
                    raise TellerError("configuration_changed")
                accounts = await TellerClient(token).get_accounts()
                if not accounts or len({row["enrollment_id"] for row in accounts}) != 1:
                    raise TellerError("invalid_enrollment")
                if record.enrollment_id and accounts[0]["enrollment_id"] != record.enrollment_id:
                    raise TellerError("invalid_enrollment")
                # At least one eligible account must be available; never imply
                # a bank's missing transaction product is an empty account.
                if not any(row["capabilities"]["transactions"] for row in accounts):
                    raise TellerError("transactions_unsupported")
                encrypted = encrypt_value(token)
            async with self.lock:
                if self._live(record).status != "discovering":
                    raise TellerError("setup_expired")
                record.accounts, record.encrypted_token, record.status = (
                    accounts,
                    encrypted,
                    "select_accounts",
                )
            return record
        except BaseException:
            async with self.lock:
                if record.status == "discovering":
                    record.status, record.encrypted_token = "failed", None
            raise

    async def activate(self, setup_id, selected):
        record = await self.get(setup_id)
        async with self.lock:
            if not record or record.status != "select_accounts":
                raise TellerError("setup_expired")
            accounts = {row["id"]: row for row in record.accounts}
            if (
                not selected
                or len(selected) > 20
                or len(set(selected)) != len(selected)
                or any(
                    key not in accounts
                    or not accounts[key]["capabilities"]["transactions"]
                    or accounts[key].get("status") == "closed"
                    for key in selected
                )
            ):
                raise TellerError("invalid_selection")
            if (
                record.application_id != settings.teller_application_id
                or record.environment != settings.teller_environment
            ):
                raise TellerError("configuration_changed")
            record.status = "saving"
            encrypted = record.encrypted_token
        try:
            require_processing_policy({"processing_policy": "local_only"})
            # Revalidate selected scopes before persistence, outside a DB txn.
            client = TellerClient(decrypt_value(encrypted))
            async with asyncio.timeout(30):
                fresh = {row["id"]: row for row in await client.get_accounts()}
                if any(
                    key not in fresh
                    or fresh[key]["enrollment_id"] != accounts[key]["enrollment_id"]
                    or not fresh[key]["capabilities"]["transactions"]
                    or fresh[key].get("status") == "closed"
                    for key in selected
                ):
                    raise TellerError("invalid_selection")
                for key in selected:
                    await client.get_transactions(
                        key,
                        start_date=record.history_start,
                        end_date=datetime.now(UTC).date().isoformat(),
                    )
            first = fresh[selected[0]]
            config = {
                "application_id": record.application_id,
                "environment": record.environment,
                "enrollment_id": first["enrollment_id"],
                "account_ids": selected,
                "history_start": record.history_start,
            }
            async with async_session() as session:
                if record.repair_stream_id:
                    stream = await session.get(
                        Stream, uuid.UUID(record.repair_stream_id), with_for_update=True
                    )
                    if (
                        not stream
                        or stream.kind != StreamKind.teller
                        or (stream.config or {}).get("enrollment_id") != record.enrollment_id
                        or stream.config.get("application_id") != record.application_id
                        or stream.config.get("environment") != record.environment
                    ):
                        raise TellerError("configuration_changed")
                    old_secret = (
                        await session.get(EncryptedSecret, stream.secret_id)
                        if stream.secret_id
                        else None
                    )
                    secret = await create_encrypted_secret(
                        decrypt_value(encrypted), session=session
                    )
                    stream.secret_id = secret.id
                    if stream.config != config:
                        stream.cursor = {}
                    stream.config, stream.enabled = config, True
                    stream.consecutive_failures, stream.last_error = 0, None
                    if old_secret:
                        await session.delete(old_secret)
                    await session.flush()
                else:
                    stream = await create_stream(
                        kind=StreamKind.teller,
                        url=f"teller:{record.application_id}:{record.environment}:{first['enrollment_id']}",
                        title=f"Teller — {first['institution']['name'] or 'Bank'}",
                        config=config,
                        secret_value=decrypt_value(encrypted),
                        poll_interval_seconds=300,
                        mode=StreamMode.capture,
                        session=session,
                    )
                await enqueue_stream_poll(stream, session=session)
                await session.commit()
            async with self.lock:
                record.status, record.stream_id, record.encrypted_token = (
                    "completed",
                    str(stream.id),
                    None,
                )
            return stream
        except BaseException:
            async with self.lock:
                record.status, record.encrypted_token = "failed", None
            raise

    async def cancel(self, setup_id):
        async with self.lock:
            row = self._live(self.records.get(setup_id))
            if not row or row.status in {"saving", "completed"}:
                raise TellerError("setup_expired")
            row.status, row.encrypted_token = "cancelled", None


setups = TellerSetups()


def public_status(record):
    return {
        "id": record.id,
        "status": record.status,
        "stream_id": record.stream_id,
        "accounts": [
            {
                key: account.get(key)
                for key in (
                    "id",
                    "name",
                    "type",
                    "subtype",
                    "last_four",
                    "currency",
                    "capabilities",
                    "status",
                )
            }
            for account in record.accounts
        ]
        if record.status == "select_accounts"
        else [],
    }
