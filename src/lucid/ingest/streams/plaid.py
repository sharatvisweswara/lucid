"""Sync selected Plaid accounts through the shared observation and document pipeline."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update

from lucid.activity.recording import observe, outcome, sync
from lucid.db import async_session
from lucid.ingest.acquire import AcquiredContent
from lucid.ingest.policy import require_processing_policy
from lucid.ingest.service import update_document_source_meta
from lucid.ingest.streams import plaid_client as plaid
from lucid.models.knowledge import Document, DocumentStatus, PlaidSyncBatch, Source, Stream
from lucid.secrets import reveal_encrypted_secret
from lucid.streams.observations import bind_observation, latest_observation, store_observation
from lucid.streams.plaid_categories import reconcile_category_modification
from lucid.streams.service import (
    disable_stream_immediately,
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


async def transaction_document(stream_id, external_id, observation):
    async with async_session() as session, session.begin():
        canonical = await session.scalar(
            select(Document).where(
                Document.stream_id == stream_id, Document.external_id == external_id
            )
        )
        if canonical is not None:
            return canonical
        # Before the resumable sync upgrade, cancellation could leave a document
        # untagged even after evidence was committed. Only adopt a unique exact
        # match to this immutable observation. Titles and amounts are not identities.
        matches = list(
            await session.scalars(
                select(Document)
                .join(Source, Source.id == Document.source_id)
                .where(
                    Source.name == "plaid",
                    Document.stream_id.is_(None),
                    Document.external_id.is_(None),
                    Document.source_meta["source_observation_id"].astext == str(observation.id),
                    Document.source_meta["observation_fingerprint"].astext
                    == observation.fingerprint,
                )
                .limit(2)
                .with_for_update(of=Document)
            )
        )
        plaid.require(len(matches) < 2, "ambiguous_document")
        if not matches:
            return None
        doc = matches[0]
        plaid.require(observation.document_id in (None, doc.id), "ambiguous_document")
        doc.stream_id, doc.external_id = stream_id, external_id
        return doc


async def save_transaction(stream, account, facts, withdrawn=None):
    external_id = f"{account['id']}:{facts['transaction_id']}"
    if withdrawn is not None:
        previous = await latest_observation(stream.id, "transaction", external_id)
        if previous is not None:
            async with async_session() as session, session.begin():
                facts = await reconcile_category_modification(session, previous, facts, withdrawn)
    from lucid.understanding.plaid_scope import capture_analysis

    observation = await store_observation(stream.id, "transaction", external_id, facts)
    doc = await transaction_document(stream.id, external_id, observation)
    if doc is None and facts["status"] == "removed":
        # A removal for an unseen posting is still a journaled tombstone.
        return
    if (
        doc is not None
        and doc.status == DocumentStatus.ready
        and (doc.source_meta or {}).get("observation_fingerprint") == observation.fingerprint
    ):
        if observation.document_id != doc.id:
            # Indexing may have been interrupted just after marking the document
            # ready. Repair the generation's queue entry before binding it.
            from lucid.understanding.service import queue_understanding

            with capture_analysis(stream):
                async with async_session() as session, session.begin():
                    await queue_understanding(session, doc.id)
            await bind_observation(observation.id, doc.id)
        observe("unchanged")
        return
    acquired = transaction_content(facts, account)
    acquired.meta["source_observation_id"] = observation.id
    # Capture the environment/profile in immutable evidence without exposing a
    # credential, provider token or client ID to a model.
    acquired.coverage["plaid_environment"] = stream.config["environment"]
    acquired.coverage["plaid_profile"] = stream.config["profile"]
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


# Each healthy catch-up job releases its worker after a small slice. The outer
# deadline remains a last resort for a single hung operation.
SLICE_SECONDS = 240
SLICE_ENTRIES = 40
CONTINUE_SECONDS = 60

PAUSE_REASONS = {
    "item_removed": "Plaid no longer has this connection. In New Entry → Plaid, "
    "choose Connect another bank to grant fresh access.",
    "authentication": "Bank access expired. Reconnect with Plaid.",
    "configuration_changed": "Plaid connection settings changed. Check the backend configuration.",
    "configuration_required": "Check the Plaid credentials and environment, then enable sync.",
    "history_limit": "Plaid cannot sync this transaction history. Contact Plaid support.",
    "ambiguous_document": "Conflicting Plaid records. Review the local source history.",
}
RETRY_REASONS = {
    "rate_limited": "Plaid requested fewer requests. Lucid will retry automatically.",
    "timeout": "Plaid sync timed out. Lucid will retry from saved progress.",
    "processing_failed": "Local indexing is incomplete. Lucid will retry from saved progress.",
    "account_unavailable": "A selected account is unavailable. Review the shared accounts with "
    "Plaid. Lucid will retry automatically.",
    "not_ready": "Plaid is preparing transaction history. Lucid will check again automatically.",
    "invalid_response": "Plaid returned unexpected data. Lucid will retry from saved progress.",
    "mutation": "Transactions changed during pagination. Lucid will retry from the saved cursor.",
}


async def finish_attempt(stream_id, *, error=None, continuing=False):
    now = datetime.now(UTC)
    async with async_session() as session, session.begin():
        row = await session.get(Stream, stream_id, with_for_update=True)
        if not row:
            return
        row.last_polled_at = now
        if error:
            row.consecutive_failures += 1
            row.last_error = RETRY_REASONS.get(
                error, "Plaid sync is temporarily unavailable. Lucid will retry automatically."
            )
            seconds = min(4 * 3600, 300 * 2 ** min(row.consecutive_failures - 1, 6))
            row.plaid_next_poll_at = now + timedelta(seconds=seconds)
            outcome(failed=True)
        else:
            row.consecutive_failures = 0
            row.last_error = None
            row.plaid_next_poll_at = (
                now + timedelta(seconds=CONTINUE_SECONDS) if continuing else None
            )
            if not continuing:
                row.last_success_at = now
            outcome()


async def stage_batch(stream, key, account, start, token):
    changes, next_cursor, status = await plaid.sync_batch(token, key, start)
    batch = PlaidSyncBatch(
        stream_id=stream.id,
        account_id=key,
        start_cursor=start,
        next_cursor=next_cursor,
        update_status=status,
        account=account,
        applied=0,
        changes=[
            {
                "facts": change.facts,
                "withdrawn": (sorted(change.withdrawn) if change.withdrawn is not None else None),
            }
            for change in changes
        ],
    )
    # No remote cursor or document is advanced until we have every provider page.
    async with async_session() as session, session.begin():
        session.add(batch)
    return batch


async def poll_accounts(stream):
    from lucid.streams.plaid_display import persist_display
    from lucid.streams.plaid_scope import production_binding_matches

    require_processing_policy({"processing_policy": "local_only"})
    config, cursor = stream.config or {}, dict(stream.cursor or {})
    plaid.require(
        config.get("profile") == plaid.profile()
        and config.get("environment") == plaid.settings.plaid_environment
        and production_binding_matches(stream, plaid.settings.plaid_environment),
        "configuration_changed",
    )
    selected = config["account_ids"]
    states = cursor.setdefault("accounts", {})
    offset = cursor.get("offset", 0) % len(selected)
    remaining = cursor.get("plaid_remaining") or selected[offset:] + selected[:offset]
    remaining = [key for key in remaining if key in selected]
    snapshot = token = None
    deadline = asyncio.get_running_loop().time() + SLICE_SECONDS
    applied = 0
    for key in remaining.copy():
        state = states.setdefault(key, {"id": key, "name": "Selected account"})
        cursor["offset"] = (selected.index(key) + 1) % len(selected)
        try:
            async with async_session() as session:
                batch = await session.get(PlaidSyncBatch, (stream.id, key))
            if batch is None:
                if snapshot is None:
                    token = await reveal_encrypted_secret(stream.secret_id)
                    plaid.require(bool(token), "configuration_required")
                    snapshot = await plaid.get_accounts(token, config["item_id"])
                    await persist_display(stream, snapshot)
                account = snapshot.accounts.get(key)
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
                batch = await stage_batch(stream, key, account, state.get("cursor"), token)
            plaid.require(batch.start_cursor == state.get("cursor"), "configuration_changed")
            # On an unexpected exit let other selected accounts go first. Keep
            # the original batch and applied offset for this account.
            cursor["plaid_remaining"] = [k for k in remaining if k != key] + [key]
            state.update(
                {
                    field: batch.account[field]
                    for field in ("name", "currency", "ledger_balance", "available_balance")
                }
            )
            cursor["coverage"] = coverage(selected, states)
            await update_stream_cursor(stream.id, cursor)
            observe("discovered", len(batch.changes) - batch.applied)
            for position in range(batch.applied, len(batch.changes)):
                if applied and (
                    applied >= SLICE_ENTRIES or asyncio.get_running_loop().time() >= deadline
                ):
                    cursor["plaid_remaining"] = remaining
                    state["update_status"] = "APPLYING_TRANSACTIONS"
                    state.pop("error", None)
                    cursor["coverage"] = coverage(selected, states)
                    await update_stream_cursor(stream.id, cursor)
                    await finish_attempt(stream.id, continuing=True)
                    return
                change = batch.changes[position]
                withdrawn = change["withdrawn"]
                await save_transaction(
                    stream,
                    batch.account,
                    change["facts"],
                    frozenset(withdrawn) if withdrawn is not None else None,
                )
                # A crash before this acknowledgement replays one idempotent document.
                async with async_session() as session, session.begin():
                    await session.execute(
                        update(PlaidSyncBatch)
                        .where(
                            PlaidSyncBatch.stream_id == stream.id, PlaidSyncBatch.account_id == key
                        )
                        .values(applied=position + 1)
                    )
                applied += 1
            state.update(cursor=batch.next_cursor, update_status=batch.update_status)
            state.pop("error", None)
            remaining.remove(key)
            cursor["plaid_remaining"] = remaining
            cursor["coverage"] = coverage(selected, states)
            # Retire the completed batch and advance its provider cursor atomically.
            async with async_session() as session, session.begin():
                await session.execute(
                    delete(PlaidSyncBatch).where(
                        PlaidSyncBatch.stream_id == stream.id, PlaidSyncBatch.account_id == key
                    )
                )
                await session.execute(
                    update(Stream).where(Stream.id == stream.id).values(cursor=cursor)
                )
        except plaid.PlaidError as exc:
            code = str(exc)
            if (
                code in PAUSE_REASONS
                or code == "rate_limited"
                or snapshot is None
                and batch is None
            ):
                raise
            if code == "not_ready":
                state["update_status"] = "NOT_READY"
            state["error"] = code
            observe("item_errors")
            remaining.remove(key)
            cursor["plaid_remaining"] = remaining
            cursor["coverage"] = coverage(selected, states)
            await update_stream_cursor(stream.id, cursor)
    cursor.pop("plaid_remaining", None)
    cursor["coverage"] = coverage(selected, states)
    await update_stream_cursor(stream.id, cursor)
    # A previous slice may have skipped a failed account before making progress elsewhere.
    error = next((states[k]["error"] for k in selected if states.get(k, {}).get("error")), None)
    await finish_attempt(stream.id, error=error)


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
            code = str(exc)
            if code in PAUSE_REASONS:
                await disable_stream_immediately(stream.id, PAUSE_REASONS[code])
            else:
                await finish_attempt(stream.id, error=code)
        except TimeoutError:
            await finish_attempt(stream.id, error="timeout")
