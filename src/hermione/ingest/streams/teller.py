"""Teller stream handler, adapted from Lucid's poller and account mappings.

Acquisition and provider semantics live here; understanding/review stay shared.
"""

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from hermione.activity.recording import observe, outcome, sync
from hermione.config import settings
from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.policy import require_processing_policy
from hermione.ingest.streams.teller_client import (
    PAGE_SIZE,
    TellerClient,
    TellerError,
    decimal_value,
    identity,
)
from hermione.models.knowledge import Document, DocumentStatus, Stream
from hermione.streams.observations import bind_observation, latest_observation, store_observation
from hermione.streams.service import (
    disable_stream_immediately,
    record_stream_failure,
    record_stream_success,
    resolve_stream_secret,
    stream_poll_lock,
    update_stream_cursor,
    upsert_stream_item,
)
from hermione.understanding.evidence import TextPart, fingerprint

NORMALIZATION_REVISION = "teller-decimal-v1"


def transaction_facts(row, account):
    """Lucid's sign mapping, preserving both original and account-holder values."""
    if row.get("account_id") != account["id"]:
        raise TellerError("invalid_response")
    provider_amount = decimal_value(row.get("amount"))
    transaction_id = identity(row.get("id"), "txn")
    try:
        date.fromisoformat(row["date"])
    except (KeyError, TypeError, ValueError):
        raise TellerError("invalid_response") from None
    if row.get("status") not in {"pending", "posted"}:
        raise TellerError("invalid_response")
    description = row.get("description")
    if not isinstance(description, str) or len(description) > 4096:
        raise TellerError("invalid_response")
    details = row.get("details") or {}
    if not isinstance(details, dict):
        raise TellerError("invalid_response")
    counterparty = details.get("counterparty") or {}
    if not isinstance(counterparty, dict):
        raise TellerError("invalid_response")
    amount = Decimal(provider_amount)
    if account.get("type") in {"credit", "loan"}:
        holder_amount = format(amount.copy_negate(), "f")
    elif account.get("type") == "depository":
        holder_amount = provider_amount
    else:
        holder_amount = None
    optional = {
        "transaction_type": row.get("type"),
        "provider_category": details.get("category"),
        "processing_status": details.get("processing_status"),
        "counterparty_name": counterparty.get("name"),
        "counterparty_type": counterparty.get("type"),
    }
    if any(
        value is not None and (not isinstance(value, str) or len(value) > 512)
        for value in optional.values()
    ):
        raise TellerError("invalid_response")
    return {
        "id": transaction_id,
        "account_id": account["id"],
        "date": row["date"],
        "description": description,
        "status": row["status"],
        "currency": account["currency"],
        "provider_amount": provider_amount,
        "account_holder_amount": holder_amount,
        "running_balance": decimal_value(row.get("running_balance"), nullable=True),
        "account": account,
        **optional,
    }


def transaction_content(facts):
    account = facts["account"]
    name = facts.get("counterparty_name") or facts["description"] or "Account transaction"
    # Signed decimal strings are already major units. Never apply the Privacy
    # minor-unit conversion to Teller values or infer income from a positive sign.
    holder = facts["account_holder_amount"]
    direction = (
        ("outgoing" if Decimal(holder) < 0 else "incoming" if Decimal(holder) > 0 else "zero")
        if holder is not None
        else "not determined"
    )
    text = (
        f"# {name}\n\nAccount: {account.get('name') or 'Selected account'}\n\n"
        f"Date: {facts['date']}\n\nStatus: {facts['status']}\n\n"
        f"Reported amount: {facts['currency']} {facts['provider_amount']}\n\n"
        f"Account-holder direction: {direction}\n\n{facts['description']}"
    )
    structured = {
        "date": facts["date"],
        "status": facts["status"],
        "transaction_type": facts["transaction_type"],
        "provider_category": facts["provider_category"],
        "account_holder_direction": direction,
        "accounting_role": "account_posting",
        "counterparty": facts["counterparty_name"],
        "account": {key: account.get(key) for key in ("name", "type", "subtype")},
        "institution": account["institution"]["name"],
        "money": {
            role: {"value": facts[key], "currency": facts["currency"]}
            for role, key in (
                ("provider_posting", "provider_amount"),
                ("account_holder_posting", "account_holder_amount"),
            )
        },
    }
    return AcquiredContent(
        raw_bytes=text.encode(),
        content_type="text/markdown",
        title=f"{name} — {facts['status']}",
        meta={
            "provider": "teller",
            "processing_policy": "local_only",
            "status": facts["status"],
            "occurred_at": facts["date"],
            "observation_fingerprint": fingerprint(facts),
            "normalization_revision": NORMALIZATION_REVISION,
        },
        structured=structured,
        text_parts=(
            TextPart(id="description", text=facts["description"], pointer="/description"),
        ),
        declared_classes=("finance",),
        coverage={"transactions": "selected_accounts_and_history", "ownership": "not_inferred"},
    )


async def _save_transaction(stream, facts):
    external_id = f"{facts['account_id']}:{facts['id']}"
    prior = await latest_observation(stream.id, "transaction", external_id)
    async with async_session() as session:
        doc = await session.scalar(
            select(Document).where(
                Document.stream_id == stream.id, Document.external_id == external_id
            )
        )
        unchanged = (
            doc is not None
            and doc.status == DocumentStatus.ready
            and (doc.source_meta or {}).get("observation_fingerprint") == fingerprint(facts)
            and (doc.source_meta or {}).get("normalization_revision") == NORMALIZATION_REVISION
        )
    if prior and unchanged and prior.fingerprint == fingerprint(facts):
        if prior.document_id != doc.id:
            await bind_observation(prior.id, doc.id)
        observe("unchanged")
        return
    saved = await store_observation(stream.id, "transaction", external_id, facts)
    acquired = transaction_content(facts)
    acquired.meta["source_observation_id"] = saved.id
    doc_id = await upsert_stream_item(acquired, "teller", stream.id, external_id)
    async with async_session() as session:
        status = await session.scalar(select(Document.status).where(Document.id == doc_id))
    if status != DocumentStatus.ready:
        raise TellerError("processing_failed")
    await bind_observation(saved.id, doc_id)
    observe("processed")


@sync
async def poll_teller_stream(stream: Stream):
    async with stream_poll_lock(stream.id) as acquired:
        if not acquired:
            outcome(skipped=True, message_key="duplicate")
            return
        async with async_session() as session:
            stream = await session.get(Stream, stream.id)
        if stream is None or not stream.enabled:
            outcome(skipped=True, message_key="unavailable")
            return
        cursor = dict(stream.cursor or {})
        if cursor.get("retry_not_before", 0) > datetime.now(UTC).timestamp():
            outcome(skipped=True, message_key="rate_limited")
            return
        try:
            async with asyncio.timeout(600):
                await _poll(stream, cursor)
        except TellerError as exc:
            if exc.code == "authentication":
                await disable_stream_immediately(
                    stream.id, "Bank access expired. Reconnect with Teller."
                )
            elif exc.code == "rate_limited":
                cursor["retry_not_before"] = datetime.now(UTC).timestamp() + exc.retry_after
                await update_stream_cursor(stream.id, cursor)
                outcome(skipped=True, message_key="rate_limited")
            else:
                await record_stream_failure(
                    stream.id,
                    "Teller sync incomplete. Check the bank connection and retry.",
                    threshold=5,
                )
        except TimeoutError:
            await record_stream_failure(
                stream.id,
                "Teller sync timed out. Saved items will not be duplicated on retry.",
                threshold=5,
            )


async def _poll(stream, cursor):
    require_processing_policy({"processing_policy": "local_only"})
    config = stream.config or {}
    # A changed server app/environment cannot silently reuse another app's token.
    if (
        config.get("application_id") != settings.teller_application_id
        or config.get("environment") != settings.teller_environment
    ):
        raise TellerError("configuration_changed")
    client = TellerClient(await resolve_stream_secret(stream, legacy_account="token"))
    accounts = {row["id"]: row for row in await client.get_accounts()}
    selected = config["account_ids"]
    states = cursor.setdefault("accounts", {})
    offset = cursor.get("account_offset", 0) % len(selected)
    failed = False
    for index in range(min(len(selected), settings.teller_accounts_per_poll)):
        account_id = selected[(offset + index) % len(selected)]
        state = dict(states.get(account_id) or {})
        account = accounts.get(account_id)
        try:
            if account is None or account["enrollment_id"] != config["enrollment_id"]:
                raise TellerError("account_unavailable")
            await store_observation(stream.id, "account", account_id, account)
            if account.get("status") == "closed":
                raise TellerError("account_closed")
            if account["capabilities"]["balances"]:
                try:
                    balances = await client.get_balances(account_id)
                    await store_observation(
                        stream.id,
                        "balance",
                        account_id,
                        {**balances, "currency": account["currency"]},
                    )
                    state.update(
                        balance_checked_at=datetime.now(UTC).isoformat(),
                        ledger_balance=balances["ledger"],
                        available_balance=balances["available"],
                        currency=account["currency"],
                    )
                    state.pop("balance_error", None)
                except TellerError as exc:
                    if exc.code in {"authentication", "rate_limited"}:
                        raise
                    state["balance_error"] = "balance_unavailable"
                    failed = True
                    observe("item_errors")
            else:
                for key in (
                    "ledger_balance",
                    "available_balance",
                    "balance_checked_at",
                    "balance_error",
                ):
                    state.pop(key, None)
            if not account["capabilities"]["transactions"]:
                raise TellerError("transactions_unsupported")
            end = state.get("scan_end") or datetime.now(UTC).date().isoformat()
            rows = await client.get_transactions(
                account_id,
                start_date=config["history_start"],
                end_date=end,
                from_id=state.get("from_id"),
            )
            facts = [transaction_facts(row, account) for row in rows]
            if any(not config["history_start"] <= row["date"] <= end for row in facts):
                raise TellerError("invalid_response")
            observe("discovered", len(facts))
            for item in reversed(facts):
                await _save_transaction(stream, item)
            if len(rows) == PAGE_SIZE:
                state.update(from_id=facts[-1]["id"], scan_end=end)
            else:
                state.pop("from_id", None)
                state.pop("scan_end", None)
                state["checked_before"] = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
            state["last_checked_at"] = datetime.now(UTC).isoformat()
            state.pop("error", None)
        except TellerError as exc:
            if exc.code in {"authentication", "rate_limited"}:
                states[account_id] = state
                await update_stream_cursor(stream.id, cursor)
                raise
            state["error"] = exc.code
            # A vanished cursor must not permanently trap the account on page 2.
            if exc.code == "not_found" and state.get("from_id"):
                state.pop("from_id", None)
            failed = True
            observe("item_errors")
        states[account_id] = state
        await update_stream_cursor(stream.id, cursor)
    cursor["account_offset"] = (
        offset + min(len(selected), settings.teller_accounts_per_poll)
    ) % len(selected)
    finished = [states.get(key, {}).get("checked_before") for key in selected]
    pending = any(
        states.get(key, {}).get("from_id")
        or states.get(key, {}).get("error")
        or states.get(key, {}).get("balance_error")
        or not states.get(key, {}).get("checked_before")
        for key in selected
    )
    cursor["coverage"] = {
        "history_start": config["history_start"],
        "checked_before": min(finished) if all(finished) else None,
        "scan_in_progress": pending,
        "next_page": 1,
        "accounts": [
            {
                "id": key,
                "name": accounts.get(key, {}).get("name") or "Selected account",
                "error": states.get(key, {}).get("error")
                or states.get(key, {}).get("balance_error"),
                "checked_before": states.get(key, {}).get("checked_before"),
                "ledger_balance": states.get(key, {}).get("ledger_balance"),
                "available_balance": states.get(key, {}).get("available_balance"),
                "currency": states.get(key, {}).get("currency"),
                "balance_checked_at": states.get(key, {}).get("balance_checked_at"),
            }
            for key in selected
        ],
    }
    cursor.pop("retry_not_before", None)
    await update_stream_cursor(stream.id, cursor)
    if failed:
        await record_stream_failure(
            stream.id,
            "Some selected bank accounts could not sync. Other account progress was saved.",
            threshold=5,
            disable_on_threshold=False,
        )
    else:
        await record_stream_success(stream.id)
