"""Bounded read-only Plaid Transactions adapter and Link credential exchange."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from lucid.config import settings

BROWSER_PATH = "/api/streams/plaid/browser/enroll"
_ENDPOINTS = {
    "/accounts/get",
    "/institutions/get_by_id",
    "/transactions/sync",
    "/transactions/get",
    "/link/token/create",
    "/item/public_token/exchange",
}


class PlaidError(Exception):
    """Finite public diagnostics; exclude provider messages and credentials."""


def require(ok, code="invalid_response"):
    if not ok:
        raise PlaidError(code)


def string(value, limit=512, *, nullable=False):
    if value is None and nullable:
        return None
    require(isinstance(value, str) and 0 < len(value) <= limit)
    return value


def identifier(value):
    value = string(value, 256)
    require(re.fullmatch(r"[a-zA-Z0-9_.-]+", value))
    return value


def money(value, nullable=False):
    if value is None and nullable:
        return None
    require(type(value) in (int, Decimal))
    amount = Decimal(value)
    require(
        amount.is_finite()
        and abs(amount.adjusted()) < 30
        and abs(amount.as_tuple().exponent) <= 30
    )
    return format(amount, "f")


def currency(value):
    require(value is None or (isinstance(value, str) and re.fullmatch("[A-Z]{3}", value)))
    return value


def iso_date(value):
    value = string(value, 10)
    try:
        require(date.fromisoformat(value).isoformat() == value)
    except ValueError:
        raise PlaidError("invalid_response") from None
    return value


def profile():
    from lucid.streams.plaid_scope import selected_scope

    scope = selected_scope()
    require(not scope or settings.plaid_environment == scope.environment, "configuration_changed")
    require(settings.plaid_client_id and settings.plaid_secret, "configuration_required")
    if settings.plaid_redirect_uri:
        try:
            uri = urlsplit(settings.plaid_redirect_uri)
            _ = uri.port  # Validate explicit ports before creating a Link token.
        except ValueError:
            raise PlaidError("configuration_required") from None
        require(
            uri.scheme == "https"
            and uri.hostname
            and not uri.username
            and not uri.password
            and uri.path == BROWSER_PATH
            and not uri.query
            and not uri.fragment,
            "configuration_required",
        )
    # Rotation of a secret for the same client does not invalidate existing Items.
    return hashlib.sha256(
        f"{settings.plaid_environment}:{settings.plaid_client_id}".encode()
    ).hexdigest()


async def call(path, payload):
    require(path in _ENDPOINTS, "endpoint_not_allowed")
    profile()
    opposite = "sandbox" if settings.plaid_environment == "production" else "production"
    for field, prefix in (("access_token", "access"), ("public_token", "public")):
        token = payload.get(field)
        require(
            not isinstance(token, str) or not token.startswith(f"{prefix}-{opposite}-"),
            "configuration_changed",
        )
    host = {"sandbox": "sandbox.plaid.com", "production": "production.plaid.com"}[
        settings.plaid_environment
    ]
    try:
        async with (
            httpx.AsyncClient(timeout=20, trust_env=False, follow_redirects=False) as client,
            client.stream(
                "POST",
                "https://" + host + path,
                headers={"Plaid-Version": "2020-09-14"},
                json={
                    **payload,
                    "client_id": settings.plaid_client_id,
                    "secret": settings.plaid_secret,
                },
            ) as response,
        ):
            if response.status_code == 429:
                raise PlaidError("rate_limited")
            raw = bytearray()
            async for chunk in response.aiter_bytes(65536):
                raw.extend(chunk)
                require(len(raw) <= 4 * 1024 * 1024)
            data = json.loads(raw, parse_float=Decimal)
            require(isinstance(data, dict))
            if response.status_code != 200:
                code = data.get("error_code")
                if code in (
                    "INVALID_ACCESS_TOKEN",
                    "INVALID_API_KEYS",
                    "UNAUTHORIZED_ENVIRONMENT",
                ):
                    raise PlaidError("configuration_required")
                if code == "TRANSACTIONS_SYNC_ITEM_LIMIT_EXCEEDED":
                    raise PlaidError("history_limit")
                if code == "ITEM_NOT_FOUND":
                    raise PlaidError("item_removed")
                if code in (
                    "ITEM_LOGIN_REQUIRED",
                    "ADDITIONAL_CONSENT_REQUIRED",
                    "ACCESS_NOT_GRANTED",
                    "USER_PERMISSION_REVOKED",
                ):
                    raise PlaidError("authentication")
                if code == "TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION":
                    raise PlaidError("mutation")
                if code in ("ACCESS_NOT_GRANTED_TO_ACCOUNT", "INVALID_ACCOUNT_ID"):
                    raise PlaidError("account_unavailable")
                if code == "PRODUCT_NOT_READY":
                    raise PlaidError("not_ready")
                if data.get("error_type") == "RATE_LIMIT_EXCEEDED":
                    raise PlaidError("rate_limited")
                raise PlaidError("provider_unavailable")
            return data
    except httpx.TimeoutException:
        raise PlaidError("timeout") from None
    except (httpx.HTTPError, ValueError, UnicodeError, RecursionError):
        raise PlaidError("provider_unavailable") from None


@dataclass(frozen=True)
class AccountSnapshot:
    accounts: dict
    institution_id: str | None
    institution_name: str | None


def display_label(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        return None
    if any(not ch.isprintable() and not ch.isspace() for ch in value):
        return None
    return " ".join(value.split())


async def institution_name(snapshot, previous):
    if snapshot.institution_name:
        return snapshot.institution_name
    cached_name = previous.get("institution_name")
    if cached_name and (
        not snapshot.institution_id or snapshot.institution_id == previous.get("institution_id")
    ):
        return cached_name
    if snapshot.institution_id:
        try:
            reply = await call(
                "/institutions/get_by_id",
                {
                    "institution_id": snapshot.institution_id,
                    "country_codes": ["US"],
                },
            )
            institution = reply.get("institution")
            if (
                isinstance(institution, dict)
                and institution.get("institution_id") == snapshot.institution_id
            ):
                return display_label(institution.get("name"))
        except PlaidError:
            # Institution display is optional; missing directory data must not block sync.
            pass
    return None


async def get_accounts(token, item_id):
    data = await call("/accounts/get", {"access_token": token})
    require(isinstance(data.get("item"), dict) and data["item"].get("item_id") == item_id)
    rows = data.get("accounts")
    require(isinstance(rows, list) and len(rows) <= 200)
    accounts = {}
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("balances"), dict))
        key = identifier(row.get("account_id"))
        require(key not in accounts)
        balances = row["balances"]
        accounts[key] = {
            "id": key,
            "name": string(row.get("name")),
            "type": string(row.get("type"), 64),
            "subtype": string(row.get("subtype"), 64, nullable=True),
            "last_four": string(row.get("mask"), 8, nullable=True),
            "ledger_balance": money(balances.get("current"), nullable=True),
            "available_balance": money(balances.get("available"), nullable=True),
            "currency": currency(balances.get("iso_currency_code")),
        }
    institution_id = data["item"].get("institution_id")
    if not isinstance(institution_id, str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]{1,256}", institution_id
    ):
        institution_id = None
    return AccountSnapshot(
        accounts, institution_id, display_label(data["item"].get("institution_name"))
    )


CATEGORY_FIELDS = ("personal_finance_category", "merchant_category_code")


@dataclass(frozen=True)
class TransactionChange:
    facts: dict
    # Only an explicit null in a modification withdraws a previously supplied category.
    withdrawn: frozenset[str] | None = None


def transaction_categories(row):
    """Keep Plaid's supplied classification separate from Lucid-generated facts."""
    fields = {}
    category = row.get("personal_finance_category")
    if category is not None:
        require(isinstance(category, dict))
        category = {
            name: string(category[name], nullable=True)
            for name in ("primary", "detailed", "confidence_level", "version")
            if name in category
        }
        if any(value is not None for value in category.values()):
            fields["personal_finance_category"] = category
    if row.get("merchant_category_code") is not None:
        fields["merchant_category_code"] = string(row["merchant_category_code"])
    # Omitting unavailable fields keeps uncategorized legacy fingerprints stable.
    return fields


def transaction(row, account_id):
    require(isinstance(row, dict) and row.get("account_id") == account_id)
    require(type(row.get("pending")) is bool)
    amount = money(row.get("amount"))
    return {
        "account_id": account_id,
        "transaction_id": identifier(row.get("transaction_id")),
        "date": iso_date(row.get("date")),
        "authorized_date": iso_date(row["authorized_date"])
        if row.get("authorized_date")
        else None,
        "description": string(row.get("original_description") or row.get("name"), 4096),
        "merchant": string(row.get("merchant_name"), nullable=True),
        "status": "pending" if row["pending"] else "posted",
        "pending_transaction_id": identifier(row["pending_transaction_id"])
        if row.get("pending_transaction_id")
        else None,
        **transaction_categories(row),
        "provider_amount": amount,
        "account_holder_amount": format(Decimal(amount).copy_negate(), "f"),
        "currency": currency(row.get("iso_currency_code")),
        "unofficial_currency": string(row.get("unofficial_currency_code"), 64, nullable=True),
    }


async def sync_batch(token, account_id, start):
    """Buffer a bounded complete provider batch before applying any page locally."""
    for attempt in range(2):
        cursor = start
        changes = {}
        try:
            for _ in range(100):
                result = await call(
                    "/transactions/sync",
                    {
                        "access_token": token,
                        "count": 100,
                        **({"cursor": cursor} if cursor else {}),
                        "options": {
                            "account_id": account_id,
                            "include_original_description": True,
                        },
                    },
                )
                for operation in ("added", "modified", "removed"):
                    rows = result.get(operation)
                    require(isinstance(rows, list) and len(rows) <= 100)
                    for row in rows:
                        require(isinstance(row, dict))
                        key = identifier(row.get("transaction_id"))
                        if operation == "removed":
                            require(row.get("account_id", account_id) == account_id)
                            changes[key] = TransactionChange(
                                {
                                    "transaction_id": key,
                                    "account_id": account_id,
                                    "status": "removed",
                                }
                            )
                        else:
                            withdrawn = (
                                frozenset(
                                    k for k in CATEGORY_FIELDS if k in row and row[k] is None
                                )
                                if operation == "modified"
                                else None
                            )
                            changes[key] = TransactionChange(
                                transaction(row, account_id), withdrawn
                            )
                require(type(result.get("has_more")) is bool)
                next_cursor = result.get("next_cursor")
                # An initial read before the first pull may return an empty cursor.
                require(isinstance(next_cursor, str) and len(next_cursor) <= 8192)
                if not result["has_more"]:
                    return (
                        changes.values(),
                        next_cursor,
                        string(
                            result.get(
                                "transactions_update_status", "TRANSACTIONS_UPDATE_STATUS_UNKNOWN"
                            ),
                            64,
                        ),
                    )
                require(next_cursor and next_cursor != cursor)
                cursor = next_cursor
            raise PlaidError("page_limit")
        except PlaidError as exc:
            if str(exc) != "mutation" or attempt:
                raise
    raise PlaidError("mutation")
