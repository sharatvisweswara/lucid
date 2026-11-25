"""Privacy acquisition and normalization. All provider I/O is bounded and GET-only."""

import asyncio
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import select

from hermione.activity.recording import observe, outcome, sync
from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent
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

BASES = {
    "live": "https://api.privacy.com/v1",
}
PAGE_SIZE = 10
MAX_RESPONSE_BYTES = 1024 * 1024
POLL_TIMEOUT_SECONDS = 600
NORMALIZATION_REVISION = "decimal-money-v2"
# Display only known ISO minor-unit exponents; unknown currencies remain exact
# provider units rather than being silently formatted with two decimals.
DISPLAY_EXPONENTS = {"USD": 2, "EUR": 2, "GBP": 2, "CAD": 2, "AUD": 2, "JPY": 0, "KWD": 3}


class PrivacyError(Exception):
    """Fixed diagnostics only; never retain HTTP bodies, URLs or credential material."""

    def __init__(self, code="unavailable", retry_after=60):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


def _identity(value):
    if not isinstance(value, str):
        raise PrivacyError("invalid_response")
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise PrivacyError("invalid_response") from None


def _fields(row, names):
    if not isinstance(row, dict):
        raise PrivacyError("invalid_response")
    result = {k: row[k] for k in names if k in row}
    if any(
        value is not None
        and (type(value) not in {str, int} or isinstance(value, str) and len(value) > 2048)
        for value in result.values()
    ):
        raise PrivacyError("invalid_response")
    return result


def card_facts(row):
    """Allowlist masked attribution; PAN/CVV/expiry and arbitrary fields never persist."""
    result = _fields(row, ("token", "last_four", "memo", "hostname", "state", "type", "created"))
    result["token"] = _identity(row.get("token"))
    if "last_four" in result and (
        not isinstance(result["last_four"], str)
        or len(result["last_four"]) != 4
        or not result["last_four"].isdigit()
    ):
        raise PrivacyError("invalid_response")
    return result


def transaction_facts(row):
    facts = _fields(
        row,
        (
            "token",
            "created",
            "amount",
            "authorization_amount",
            "settled_amount",
            "merchant_amount",
            "merchant_authorization_amount",
            "merchant_currency",
            "acquirer_fee",
            "status",
            "result",
        ),
    )
    facts["token"] = _identity(row.get("token"))
    for key in (
        "amount",
        "authorization_amount",
        "settled_amount",
        "merchant_amount",
        "merchant_authorization_amount",
        "acquirer_fee",
    ):
        if key in facts and facts[key] is not None and type(facts[key]) is not int:
            raise PrivacyError("invalid_response")
    if not isinstance(facts.get("created"), str) or not isinstance(facts.get("status"), str):
        raise PrivacyError("invalid_response")
    try:
        datetime.fromisoformat(facts["created"].replace("Z", "+00:00"))
    except ValueError:
        raise PrivacyError("invalid_response") from None
    facts["merchant"] = _fields(
        row.get("merchant") or {},
        (
            "descriptor",
            "city",
            "country",
            "state",
            "mcc",
            "acceptor_id",
        ),
    )
    card = row.get("card")
    if card:
        facts["card"] = card_facts(card)
    elif row.get("card_token"):
        facts["card"] = {"token": _identity(row["card_token"])}
    for collection, names in (
        ("events", ("token", "amount", "created", "type", "result")),
        ("funding", ("token", "amount", "type")),
    ):
        values = row.get(collection) or []
        if not isinstance(values, list) or len(values) > 1000:
            raise PrivacyError("invalid_response")
        facts[collection] = []
        for item in values:
            safe = _fields(item, names)
            safe["token"] = _identity(item.get("token"))
            if type(safe.get("amount")) is not int:
                raise PrivacyError("invalid_response")
            facts[collection].append(safe)
    # Do not label provider/funding amounts with merchant_currency. The API
    # reports that currency for merchant_amount, not for every monetary role.
    facts["provider_currency"] = None
    facts["accounting_role"] = "payment_evidence"
    return facts


class PrivacyClient:
    def __init__(self, token, environment="live"):
        if environment not in BASES or not token or any(c.isspace() for c in token):
            raise PrivacyError("invalid_configuration")
        self._token = token
        self._base = BASES[environment]

    async def page(self, resource, *, page=1, begin=None, end=None):
        if resource not in {"cards", "transactions"} or type(page) is not int or page < 1:
            raise PrivacyError("invalid_configuration")
        params = {"page": page, "page_size": PAGE_SIZE}
        if resource == "transactions":
            if begin:
                params["begin"] = begin
            if end:
                params["end"] = end
        try:
            async with (
                httpx.AsyncClient(timeout=20, follow_redirects=False) as client,
                client.stream(
                    "GET",
                    f"{self._base}/{resource}",
                    params=params,
                    headers={"Authorization": f"api-key {self._token}"},
                ) as response,
            ):
                if response.status_code in (401, 403):
                    raise PrivacyError("authentication")
                if response.status_code == 429:
                    delay = response.headers.get("retry-after", "60")
                    raise PrivacyError(
                        "rate_limited",
                        min(max(int(delay), 1), 3600) if delay.isdigit() else 60,
                    )
                if response.status_code != 200:
                    raise PrivacyError()
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise PrivacyError("response_too_large")
            data = json.loads(raw)
            rows = data["data"]
            total = data["total_pages"]
            if (
                not isinstance(rows, list)
                or len(rows) > PAGE_SIZE
                or type(total) is not int
                or not 0 <= total <= 100000
                or data.get("page") != page
                or (page < total and not rows)
            ):
                raise PrivacyError("invalid_response")
            clean = card_facts if resource == "cards" else transaction_facts
            return [clean(row) for row in rows], page < total
        except PrivacyError:
            raise
        except Exception:
            raise PrivacyError("unavailable") from None


def transaction_content(facts):
    merchant = facts["merchant"].get("descriptor") or "Unknown merchant"
    lines = [f"# {merchant}", f"Status: {facts['status']}", f"Occurred: {facts['created']}"]
    currency = facts.get("merchant_currency")
    amount = facts.get("merchant_amount")
    # Only format currencies with an explicit known exponent; never use floats.
    exponent = DISPLAY_EXPONENTS.get(currency)
    if exponent is not None and type(amount) is int:
        value = Decimal(amount).scaleb(-exponent)
        lines.append(f"Merchant amount: {currency} {value:.{exponent}f}")
    elif amount is not None:
        lines.append(
            f"Merchant amount: {amount} minor units ({currency or 'currency not supplied'})"
        )
    for event in facts["events"]:
        lines.append(
            f"Event: {event.get('type', 'Unknown')} on {event.get('created', 'unknown date')}"
        )
    text = "\n\n".join(lines)
    # Opaque IDs/funding references stay in structured evidence, out of model text.
    description = facts["merchant"].get("descriptor") or ""
    return AcquiredContent(
        raw_bytes=text.encode(),
        content_type="text/markdown",
        title=f"{merchant} — {facts['status']}",
        meta={
            "processing_policy": "local_only",
            "provider": "privacy",
            "status": facts["status"],
            "occurred_at": facts["created"],
            "observation_fingerprint": fingerprint(facts),
            "normalization_revision": NORMALIZATION_REVISION,
        },
        structured={
            "created": facts["created"],
            "status": facts["status"],
            "result": facts.get("result"),
            "accounting_role": "payment_evidence",
            "merchant": {k: v for k, v in facts["merchant"].items() if k != "acceptor_id"},
            "money": {
                role: {
                    # Models receive decimal money, never integer minor units to
                    # reinterpret. Exact provider integers stay in observations.
                    "value": (
                        f"{Decimal(facts[key]).scaleb(-DISPLAY_EXPONENTS[reported_currency]):.{DISPLAY_EXPONENTS[reported_currency]}f}"
                        if type(facts.get(key)) is int and reported_currency in DISPLAY_EXPONENTS
                        else None
                    ),
                    "currency": reported_currency,
                }
                for role, key, reported_currency in (
                    ("provider_current", "amount", None),
                    ("authorization", "authorization_amount", None),
                    ("settlement", "settled_amount", None),
                    ("merchant_current", "merchant_amount", currency),
                    ("merchant_authorization", "merchant_authorization_amount", currency),
                    ("acquirer_fee", "acquirer_fee", None),
                )
            },
            "events": [
                # Event amounts use the unreported provider currency. Do not
                # expose ambiguous raw cents beside formatted merchant money.
                {key: value for key, value in event.items() if key not in {"token", "amount"}}
                for event in facts["events"]
            ],
            "event_semantics": "Lifecycle stages of one transaction, not separate payments.",
        },
        text_parts=(
            TextPart(id="merchant_description", text=description, pointer="/merchant/descriptor"),
        ),
        declared_classes=("finance",),
        coverage={
            "transactions": "selected_history",
            "bank_posting": "not_acquired",
            "currency": "merchant_only",
        },
    )


async def _save_transaction(stream, facts):
    identity = facts["token"]
    previous = await latest_observation(stream.id, "transaction", identity)
    async with async_session() as session:
        doc = await session.scalar(
            select(Document).where(
                Document.stream_id == stream.id,
                Document.external_id == identity,
            )
        )
        ready = (
            doc is not None
            and doc.status == DocumentStatus.ready
            and (doc.source_meta or {}).get("observation_fingerprint") == fingerprint(facts)
            and (doc.source_meta or {}).get("normalization_revision") == NORMALIZATION_REVISION
        )
    if previous is not None and previous.fingerprint == fingerprint(facts) and ready:
        if previous.document_id != doc.id:
            await bind_observation(previous.id, doc.id)
        observe("unchanged")
        return
    observation = await store_observation(stream.id, "transaction", identity, facts)
    acquired = transaction_content(facts)
    acquired.meta["source_observation_id"] = observation.id
    document_id = await upsert_stream_item(acquired, "privacy", stream.id, identity)
    async with async_session() as session:
        status = await session.scalar(select(Document.status).where(Document.id == document_id))
    if status != DocumentStatus.ready:
        raise PrivacyError("processing_failed")
    await bind_observation(observation.id, document_id)
    observe("processed")


@sync
async def poll_privacy_stream(stream: Stream):
    async with stream_poll_lock(stream.id) as acquired:
        if not acquired:
            outcome(skipped=True, message_key="duplicate")
            return
        # Reload inside the lock, rather than using a scheduler's stale cursor.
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
            async with asyncio.timeout(POLL_TIMEOUT_SECONDS):
                await _poll(stream, cursor)
        except PrivacyError as exc:
            if exc.code == "authentication":
                await disable_stream_immediately(
                    stream.id, "Privacy access denied. Check the API key."
                )
            elif exc.code == "rate_limited":
                cursor["retry_not_before"] = datetime.now(UTC).timestamp() + exc.retry_after
                await update_stream_cursor(stream.id, cursor)
                outcome(skipped=True, message_key="rate_limited")
            else:
                await record_stream_failure(
                    stream.id,
                    "Privacy sync incomplete. Check source and local model settings, then retry.",
                    threshold=5,
                )
        except TimeoutError:
            await record_stream_failure(
                stream.id,
                "Privacy sync timed out; completed items were saved. Retry to continue.",
                threshold=5,
            )


async def _poll(stream, cursor):
    from hermione.ingest.policy import require_processing_policy

    require_processing_policy({"processing_policy": "local_only"})
    config = stream.config or {}
    start = date.fromisoformat(config["history_start"])
    token = await resolve_stream_secret(stream, legacy_account="token")
    client = PrivacyClient(token, config["environment"])
    cursor.pop("retry_not_before", None)
    # Cycle through the entire explicitly selected history to catch updates to
    # old pending/settled records. No newest-ID shortcut or silent deletion.
    end = cursor.get("scan_end") or (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    cursor["scan_end"] = end
    card_page = cursor.get("card_page", 1)
    cards, more_cards = await client.page("cards", page=card_page)
    for card in cards:
        await store_observation(stream.id, "card", card["token"], card)
        observe("metadata_fetches")
    cursor["card_page"] = card_page + 1 if more_cards else 1
    page = cursor.get("transaction_page", 1)
    rows, more = await client.page("transactions", page=page, begin=start.isoformat(), end=end)
    observe("discovered", len(rows))
    for facts in rows:
        await _save_transaction(stream, facts)
    # No cursor advance on partial-page failure. Successful items replay cheaply.
    cursor["transaction_page"] = page + 1 if more else 1
    if not more:
        cursor.pop("scan_end", None)
        cursor["history_checked_through"] = end
    cursor["coverage"] = {
        "history_start": start.isoformat(),
        "checked_before": cursor.get("history_checked_through"),
        "scan_in_progress": more,
        "next_page": cursor["transaction_page"],
    }
    await update_stream_cursor(stream.id, cursor)
    await record_stream_success(stream.id)
