"""Durable, capability-bound external-browser handoff for a single-user backend."""

import hashlib
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, text

from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.policy import require_processing_policy
from lucid.ingest.streams import plaid_client as plaid
from lucid.models.knowledge import EncryptedSecret, PlaidSetup, PlaidSyncBatch, Stream, StreamKind
from lucid.secrets import decrypt_value, encrypt_value
from lucid.streams.plaid_display import FALLBACK_TITLE, apply_display
from lucid.streams.plaid_scope import production_binding_matches
from lucid.streams.queue import enqueue_stream_poll
from lucid.streams.service import create_stream, stream_poll_lock

TTL = timedelta(minutes=30)
ELIGIBLE = {"depository", "credit", "loan"}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def active(record):
    plaid.require(
        record is not None
        and record.expires_at > datetime.now(UTC)
        and record.status not in ("cancelled", "completed"),
        "setup_expired",
    )
    plaid.require(record.profile == plaid.profile(), "configuration_changed")
    return record


async def create(repair_id):
    require_processing_policy({"processing_policy": "local_only"})
    current = plaid.profile()
    capability = secrets.token_urlsafe(32)
    async with async_session() as session:
        # Serialize first-use attempts across API processes, including when no row exists.
        await session.execute(text("SELECT pg_advisory_xact_lock(48617931209971)"))
        if repair_id:
            stream = await session.get(Stream, repair_id)
            plaid.require(
                stream
                and stream.kind == StreamKind.plaid
                and (stream.config or {}).get("profile") == current
                and production_binding_matches(stream, settings.plaid_environment)
                and stream.config.get("environment") == settings.plaid_environment
                and stream.secret_id,
                "invalid_selection",
            )
        now = datetime.now(UTC)
        await session.execute(
            delete(PlaidSetup).where(
                PlaidSetup.profile == current,
                PlaidSetup.expires_at <= now,
                PlaidSetup.status.in_(("completed", "cancelled", "pending")),
            )
        )
        row = await session.scalar(
            select(PlaidSetup)
            .where(
                PlaidSetup.profile == current,
                PlaidSetup.repair_stream_id == repair_id,
                PlaidSetup.status.not_in(("completed", "cancelled")),
            )
            .with_for_update()
        )
        if row is None:
            row = PlaidSetup(
                id=secrets.token_urlsafe(24),
                profile=current,
                repair_stream_id=repair_id,
                status="pending",
                accounts=[],
            )
            session.add(row)
        # Reopen the same attempt on restart. An uncertain exchange stays fenced.
        if row.status == "exchanging" and row.expires_at <= now:
            row.status = "failed"
        row.capability_hash = digest(capability)
        # Reopening an unexpired Link must not extend the provider token's lifetime.
        if row.status != "pending" or row.expires_at is None:
            row.expires_at = now + TTL
        await session.commit()
        return row, capability


async def locked(session, capability):
    row = await session.scalar(
        select(PlaidSetup)
        .where(PlaidSetup.capability_hash == digest(capability))
        .with_for_update()
    )
    return active(row)


async def browser_config(capability):
    async with async_session() as session:
        row = await locked(session, capability)
        if row.status == "select_accounts":
            return {"status": row.status}
        if row.status == "discovering":
            await discover(session, row)
            await session.commit()
            return {"status": row.status}
        plaid.require(row.status == "pending", "exchange_uncertain")
        if row.link_ciphertext:
            return {"link_token": decrypt_value(row.link_ciphertext)}
        payload = {
            "client_name": "Lucid",
            "language": "en",
            "country_codes": ["US"],
            "user": {"client_user_id": "lucid-" + row.profile[:40]},
        }
        if row.repair_stream_id:
            stream = await session.get(Stream, row.repair_stream_id)
            plaid.require(
                stream
                and stream.secret_id
                and stream.config.get("profile") == row.profile
                and production_binding_matches(stream, settings.plaid_environment)
                and stream.config.get("environment") == settings.plaid_environment,
                "invalid_selection",
            )
            secret = await session.get(EncryptedSecret, stream.secret_id)
            plaid.require(secret is not None, "invalid_selection")
            payload["access_token"] = decrypt_value(secret.ciphertext)
            payload["update"] = {"account_selection_enabled": True}
            row.item_id = stream.config["item_id"]
            row.token_ciphertext = secret.ciphertext
        else:
            payload.update(products=["transactions"], transactions={"days_requested": 90})
        if settings.plaid_redirect_uri:
            payload["redirect_uri"] = settings.plaid_redirect_uri
        reply = await plaid.call("/link/token/create", payload)
        token = plaid.string(reply.get("link_token"), 2048)
        row.link_ciphertext = encrypt_value(token)
        await session.commit()
        return {"link_token": token}


def discovered_accounts(row):
    # Pending attempts from earlier builds stored only the account list.
    return row.accounts.get("accounts", []) if isinstance(row.accounts, dict) else row.accounts


async def discover(session, row):
    snapshot = await plaid.get_accounts(decrypt_value(row.token_ciphertext), row.item_id)
    accounts = [
        {k: account[k] for k in ("id", "name", "type", "subtype", "last_four", "currency")}
        for account in snapshot.accounts.values()
        if account["type"] in ELIGIBLE
    ]
    row.accounts = {
        "accounts": accounts,
        "institution_id": snapshot.institution_id,
        "institution_name": snapshot.institution_name,
    }
    row.status = "select_accounts"
    row.link_ciphertext = None


async def complete(capability, public_token):
    async with async_session() as session:
        row = await locked(session, capability)
        if row.status == "select_accounts":
            return
        if row.status == "pending":
            plaid.require(row.link_ciphertext is not None, "setup_expired")
            if not row.repair_stream_id:
                plaid.require(public_token and public_token.startswith("public-"), "invalid_token")
                # Commit before the one-use network exchange. An ambiguous failure
                # blocks another exchange until the operator deliberately cancels.
                row.status = "exchanging"
                await session.commit()
                try:
                    reply = await plaid.call(
                        "/item/public_token/exchange", {"public_token": public_token}
                    )
                    token = plaid.string(reply.get("access_token"), 2048)
                    item = plaid.identifier(reply.get("item_id"))
                except plaid.PlaidError:
                    row.status = "failed"
                    await session.commit()
                    raise plaid.PlaidError("exchange_uncertain") from None
                row = await session.get(
                    PlaidSetup, row.id, with_for_update=True, populate_existing=True
                )
                plaid.require(row.status == "exchanging", "setup_expired")
                row.item_id, row.token_ciphertext = item, encrypt_value(token)
            row.status = "discovering"
            await session.commit()
        # Persist the Item before any subsequent network read. Retrying discovery
        # reuses its token and never exchanges the same public token again.
        row = await session.get(PlaidSetup, row.id, with_for_update=True, populate_existing=True)
        if row.status == "select_accounts":
            return
        plaid.require(row.status == "discovering", "exchange_uncertain")
        await discover(session, row)
        await session.commit()


async def get(setup_id):
    async with async_session() as session:
        row = await session.get(PlaidSetup, setup_id)
        if row is None or row.profile != plaid.profile():
            return None
        status = row.status
        if status == "exchanging":
            status = "discovering" if row.expires_at > datetime.now(UTC) else "failed"
        elif status not in ("completed", "cancelled") and row.expires_at <= datetime.now(UTC):
            status = "expired"
        return {
            "id": row.id,
            "status": status,
            "stream_id": row.stream_id,
            "accounts": discovered_accounts(row) if status == "select_accounts" else [],
        }


async def cancel(setup_id):
    async with async_session() as session:
        row = await session.get(PlaidSetup, setup_id, with_for_update=True)
        plaid.require(
            row and row.profile == plaid.profile() and row.status != "completed", "setup_expired"
        )
        # The provider might still be handling an in-flight one-use exchange.
        if row.status == "exchanging":
            plaid.require(row.expires_at <= datetime.now(UTC), "exchange_uncertain")
        row.status, row.accounts = "cancelled", []
        row.token_ciphertext = row.link_ciphertext = None
        await session.commit()


async def activate(setup_id, selected):
    require_processing_policy({"processing_policy": "local_only"})
    async with async_session() as session:
        row = await session.get(PlaidSetup, setup_id, with_for_update=True)
        if row and row.status == "completed":
            plaid.require(row.profile == plaid.profile(), "configuration_changed")
            stream = await session.get(Stream, row.stream_id)
            plaid.require(stream and stream.config["account_ids"] == selected, "setup_expired")
            return stream
        active(row)
        plaid.require(row.status == "select_accounts", "setup_expired")
        known = {account["id"] for account in discovered_accounts(row)}
        plaid.require(
            1 <= len(selected) <= 20
            and len(set(selected)) == len(selected)
            and set(selected) <= known,
            "invalid_selection",
        )
        token = decrypt_value(row.token_ciphertext)
        snapshot = await plaid.get_accounts(token, row.item_id)
        # Both reads verified row.item_id. Reuse discovery metadata if the
        # optional fields were omitted from the activation response.
        discovered = row.accounts if isinstance(row.accounts, dict) else {}
        if not snapshot.institution_id or snapshot.institution_id == discovered.get(
            "institution_id"
        ):
            snapshot = replace(
                snapshot,
                institution_id=snapshot.institution_id or discovered.get("institution_id"),
                institution_name=snapshot.institution_name or discovered.get("institution_name"),
            )
        fresh = snapshot.accounts
        plaid.require(
            all(key in fresh and fresh[key]["type"] in ELIGIBLE for key in selected),
            "invalid_selection",
        )
        config = {
            "profile": row.profile,
            "item_id": row.item_id,
            "environment": settings.plaid_environment,
            "account_ids": selected,
        }
        if row.repair_stream_id:
            async with stream_poll_lock(row.repair_stream_id) as acquired:
                plaid.require(acquired, "poll_running")
                stream = await session.get(Stream, row.repair_stream_id, with_for_update=True)
                plaid.require(
                    stream
                    and stream.kind == StreamKind.plaid
                    and stream.secret_id
                    and stream.config["item_id"] == row.item_id
                    and stream.config["profile"] == row.profile
                    and production_binding_matches(stream, settings.plaid_environment)
                    and stream.config.get("environment") == settings.plaid_environment,
                    "configuration_changed",
                )
                name = await plaid.institution_name(snapshot, stream.config.get("display") or {})
                apply_display(stream, snapshot, name, selected)
                stream.config, stream.enabled = {**stream.config, **config}, True
                stream.last_error, stream.consecutive_failures = None, 0
                stream.plaid_next_poll_at = None
                cursor = dict(stream.cursor or {})
                cursor["accounts"] = {
                    key: value
                    for key, value in cursor.get("accounts", {}).items()
                    if key in selected
                }
                await session.execute(
                    delete(PlaidSyncBatch).where(
                        PlaidSyncBatch.stream_id == stream.id,
                        PlaidSyncBatch.account_id.not_in(selected),
                    )
                )
                cursor.pop("plaid_remaining", None)
                cursor.pop("coverage", None)
                stream.cursor = cursor
                await finish(session, row, stream)
        else:
            stream = await create_stream(
                kind=StreamKind.plaid,
                url=f"plaid:{settings.plaid_environment}:{row.profile}:{row.item_id}",
                title=FALLBACK_TITLE,
                config=config,
                secret_value=token,
                poll_interval_seconds=14400,
                session=session,
            )
            name = await plaid.institution_name(snapshot, {})
            apply_display(stream, snapshot, name, selected, new=True)
            await finish(session, row, stream)
        return stream


async def finish(session, row, stream):
    await enqueue_stream_poll(stream, session=session)
    row.status, row.stream_id, row.accounts = "completed", stream.id, []
    row.token_ciphertext = row.link_ciphertext = None
    await session.commit()
