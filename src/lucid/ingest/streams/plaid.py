"""Sync selected Plaid accounts through the shared observation and document pipeline."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select

from lucid.activity.recording import observe, outcome, sync
from lucid.db import async_session
from lucid.ingest.acquire import AcquiredContent
from lucid.ingest.policy import require_processing_policy
from lucid.ingest.service import update_document_source_meta
from lucid.ingest.streams import plaid_client as plaid
from lucid.models.knowledge import Document, DocumentStatus, Stream
from lucid.secrets import reveal_encrypted_secret
from lucid.streams.observations import bind_observation, latest_observation, store_observation
from lucid.streams.plaid_categories import reconcile_category_modification
from lucid.streams.service import (
    disable_stream_immediately,
    record_stream_failure,
    record_stream_success,
    stream_poll_lock,
    update_stream_cursor,
    upsert_stream_item,
)
from lucid.understanding.evidence import TextPart, fingerprint


def transaction_content(facts, account):
    status = facts["status"]
    structured = {
        "status": status,
        "account": {k: account[k] for k in ("name", "type", "subtype")},
        "transaction_id": facts["transaction_id"],
        "account_id": account["id"],
    }
    meta = {
        "provider": "plaid",
        "processing_policy": "local_only",
        "status": status,
        "observation_fingerprint": fingerprint(facts),
        "normalization_revision": "plaid-decimal-v1",
    }
    parts = ()
    if status == "removed":
        title = "Removed bank transaction"
        body = "Plaid removed this posting. Its prior versions remain in source history."
    else:
        description = facts["description"]
        title = f"{facts['merchant'] or description} — {status}"
        denomination = facts["currency"] or facts["unofficial_currency"] or "unknown currency"
        body = (
            f"{description}\n\nDate: {facts['date']}\n\nAccount: {account['name']}\n\n"
            f"Status: {status}\n\nAccount-holder amount: "
            f"{denomination} {facts['account_holder_amount']}"
        )
        meta["occurred_at"] = facts["date"]
        structured.update(
            date=facts["date"],
            authorized_date=facts["authorized_date"],
            accounting_role="account_posting",
            counterparty=facts["merchant"],
            original_description=description,
            pending_transaction_id=facts["pending_transaction_id"],
            unofficial_currency=facts["unofficial_currency"],
            money={
                role: {"value": facts[key], "currency": facts["currency"]}
                for role, key in (
                    ("provider_posting", "provider_amount"),
                    ("account_holder_posting", "account_holder_amount"),
                )
            },
        )
        for field in plaid.CATEGORY_FIELDS:
            if field in facts:
                structured[field] = facts[field]
        parts = (TextPart(id="description", text=description, pointer="/description"),)
    return AcquiredContent(
        raw_bytes=f"# {title}\n\n{body}".encode(),
        content_type="text/markdown",
        title=title,
        meta=meta,
        structured=structured,
        text_parts=parts,
        declared_classes=("finance",),
        coverage={"transactions": "selected_accounts", "ownership": "not_inferred"},
    )


async def save_transaction(stream, account, facts, withdrawn=None):
    external_id = f"{account['id']}:{facts['transaction_id']}"
    if withdrawn is not None:
        previous = await latest_observation(stream.id, "transaction", external_id)
        if previous is not None:
            async with async_session() as session, session.begin():
                facts = await reconcile_category_modification(session, previous, facts, withdrawn)
    observation = await store_observation(stream.id, "transaction", external_id, facts)
    async with async_session() as session:
        doc = await session.scalar(
            select(Document).where(
                Document.stream_id == stream.id, Document.external_id == external_id
            )
        )
    if doc is None and facts["status"] == "removed":
        # A removal for an unseen posting is still a journaled tombstone.
        return
    if (
        doc is not None
        and doc.status == DocumentStatus.ready
        and (doc.source_meta or {}).get("observation_fingerprint") == observation.fingerprint
    ):
        if observation.document_id != doc.id:
            await bind_observation(observation.id, doc.id)
        observe("unchanged")
        return
    acquired = transaction_content(facts, account)
    acquired.meta["source_observation_id"] = observation.id
    # Capture the environment/profile in immutable evidence without exposing a
    # credential, provider token or client ID to a model.
    acquired.coverage["plaid_environment"] = stream.config["environment"]
    acquired.coverage["plaid_profile"] = stream.config["profile"]
    from lucid.understanding.plaid_scope import capture_analysis

    with capture_analysis(stream):
        if doc and doc.status == DocumentStatus.ready and doc.raw_content == acquired.raw_bytes:
            # Version changed source facts without rebuilding unchanged text and embeddings.
            await update_document_source_meta(
                doc.id, {**(doc.source_meta or {}), **acquired.meta}, acquired=acquired
            )
            doc_id = doc.id
        else:
            doc_id = await upsert_stream_item(acquired, "plaid", stream.id, external_id)
    async with async_session() as session:
        plaid.require(
            await session.scalar(select(Document.status).where(Document.id == doc_id))
            == DocumentStatus.ready,
            "processing_failed",
        )
    await bind_observation(observation.id, doc_id)
    observe("processed")


def coverage(selected, states):
    return {
        "scan_in_progress": any(
            states.get(key, {}).get("update_status") != "HISTORICAL_UPDATE_COMPLETE"
            or states.get(key, {}).get("error")
            for key in selected
        ),
        "next_page": 1,
        "accounts": [
            {
                field: value
                for field, value in states.get(
                    key, {"id": key, "name": "Selected account"}
                ).items()
                if field
                in {
                    "id",
                    "name",
                    "error",
                    "update_status",
                    "currency",
                    "balance_checked_at",
                    "ledger_balance",
                    "available_balance",
                }
            }
            for key in selected
        ],
    }


async def poll_accounts(stream):
    from lucid.streams.plaid_scope import production_binding_matches

    require_processing_policy({"processing_policy": "local_only"})
    config, cursor = stream.config or {}, dict(stream.cursor or {})
    plaid.require(
        config.get("profile") == plaid.profile()
        and config.get("environment") == plaid.settings.plaid_environment
        and production_binding_matches(stream, plaid.settings.plaid_environment),
        "configuration_changed",
    )
    token = await reveal_encrypted_secret(stream.secret_id)
    from lucid.streams.plaid_display import persist_display

    snapshot = await plaid.get_accounts(token, config["item_id"])
    await persist_display(stream, snapshot)
    accounts = snapshot.accounts
    selected = config["account_ids"]
    states = cursor.setdefault("accounts", {})
    failed = False
    # Rotate the starting account in case expensive processing exhausts a poll deadline.
    offset = cursor.get("offset", 0) % len(selected)
    for i in range(len(selected)):
        key = selected[(offset + i) % len(selected)]
        state = states.setdefault(key, {"id": key, "name": "Selected account"})
        cursor["offset"] = (offset + i + 1) % len(selected)
        cursor["coverage"] = coverage(selected, states)
        await update_stream_cursor(stream.id, cursor)
        try:
            account = accounts.get(key)
            plaid.require(
                account and account["type"] in {"depository", "loan", "credit"},
                "account_unavailable",
            )
            await store_observation(stream.id, "account", key, account)
            state.update(
                {
                    name: account[name]
                    for name in ("name", "currency", "ledger_balance", "available_balance")
                }
            )
            state["balance_checked_at"] = datetime.now(UTC).isoformat()
            changes, next_cursor, status = await plaid.sync_batch(token, key, state.get("cursor"))
            observe("discovered", len(changes))
            for change in changes:
                await save_transaction(stream, account, change.facts, change.withdrawn)
            # Only advance after every document and observation is durable.
            state.update(cursor=next_cursor, update_status=status)
            state.pop("error", None)
        except plaid.PlaidError as exc:
            if str(exc) in (
                "authentication",
                "item_removed",
                "rate_limited",
                "configuration_required",
                "configuration_changed",
            ):
                raise
            if str(exc) == "not_ready":
                state["update_status"] = "NOT_READY"
                state.pop("error", None)
            else:
                state["error"] = str(exc)
                failed = True
                observe("item_errors")
        cursor["coverage"] = coverage(selected, states)
        await update_stream_cursor(stream.id, cursor)
    if failed:
        await record_stream_failure(
            stream.id,
            "Some selected accounts could not sync. Check the connection and retry.",
            threshold=5,
            disable_on_threshold=False,
        )
    else:
        await record_stream_success(stream.id)


@sync
async def poll_plaid_stream(stream: Stream, *, worker_environment=None):
    async with stream_poll_lock(stream.id) as acquired:
        if not acquired:
            outcome(skipped=True, message_key="duplicate")
            return
        async with async_session() as session:
            stream = await session.get(Stream, stream.id)
        if stream is None or not stream.enabled:
            outcome(skipped=True, message_key="unavailable")
            return
        from lucid.streams.queue import can_sync

        if worker_environment is not None and (
            not can_sync(stream)
            or stream.kind.value != "plaid"
            or (stream.config or {}).get("environment") != worker_environment
            or plaid.settings.plaid_environment != worker_environment
            or stream.config.get("profile") != plaid.profile()
        ):
            outcome(skipped=True, message_key="unavailable")
            return
        try:
            async with asyncio.timeout(600):
                await poll_accounts(stream)
        except plaid.PlaidError as exc:
            if str(exc) == "item_removed":
                await disable_stream_immediately(
                    stream.id,
                    "Plaid no longer has this connection. In New Entry → Plaid, "
                    "choose Connect another bank to grant fresh access.",
                )
            elif str(exc) == "authentication":
                await disable_stream_immediately(
                    stream.id, "Bank access expired. Reconnect with Plaid."
                )
            else:
                await record_stream_failure(
                    stream.id,
                    "Plaid sync is unavailable. Check the connection and retry.",
                    threshold=5,
                    disable_on_threshold=str(exc) != "rate_limited",
                )
        except TimeoutError:
            await record_stream_failure(
                stream.id,
                "Plaid sync timed out. The next sync resumes from saved progress.",
                threshold=5,
            )
