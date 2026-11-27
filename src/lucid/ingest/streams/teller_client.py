"""Lucid Archive Teller client adapted to bounded GET-only Lucid conventions.

Adapted from lucid-plugin-teller/client.py. No Lucid Archive runtime or secret store.
"""

import json
import re
import ssl
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography import x509

from lucid.config import settings

BASE = "https://api.teller.io"
PAGE_SIZE = 10
MAX_BYTES = 1024 * 1024


class TellerError(Exception):
    """Finite diagnostics; never propagate provider responses or auth values."""

    def __init__(self, code="unavailable", retry_after=60):
        super().__init__(code)
        self.code, self.retry_after = code, retry_after


def identity(value, prefix):
    if not isinstance(value, str) or not re.fullmatch(prefix + r"_[A-Za-z0-9]{1,100}", value):
        raise TellerError("invalid_response")
    return value


def decimal_value(value, *, nullable=False):
    if value is None and nullable:
        return None
    if (
        not isinstance(value, str)
        or len(value) > 64
        or not re.fullmatch(r"-?\d+(?:\.\d+)?", value)
    ):
        raise TellerError("invalid_response")
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise TellerError("invalid_response") from None
    if not result.is_finite():
        raise TellerError("invalid_response")
    return format(result, "f")


def tls_context():
    """Modern httpx SSLContext equivalent of Lucid Archive's cert=(cert_path, key_path)."""
    if not re.fullmatch(r"app_[A-Za-z0-9]+", settings.teller_application_id):
        raise TellerError("configuration_required")
    context = ssl.create_default_context()
    if settings.teller_environment == "sandbox" and not (
        settings.teller_cert_path or settings.teller_key_path
    ):
        return context
    try:
        certificate = x509.load_pem_x509_certificate(Path(settings.teller_cert_path).read_bytes())
        if (
            not certificate.not_valid_before_utc
            <= datetime.now(UTC)
            < certificate.not_valid_after_utc
        ):
            raise ValueError
        context.load_cert_chain(settings.teller_cert_path, settings.teller_key_path)
    except (OSError, ValueError, ssl.SSLError):
        raise TellerError("certificate_unavailable") from None
    return context


def account_facts(row):
    if not isinstance(row, dict):
        raise TellerError("invalid_response")
    account_id = identity(row.get("id"), "acc")
    currency = row.get("currency")
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise TellerError("invalid_response")
    institution = row.get("institution") or {}
    if not isinstance(institution, dict):
        raise TellerError("invalid_response")
    institution = {key: institution.get(key) or "" for key in ("id", "name")}
    if any(not isinstance(value, str) or len(value) > 512 for value in institution.values()):
        raise TellerError("invalid_response")
    safe = {key: row.get(key) for key in ("name", "type", "subtype", "status", "last_four")}
    if any(
        value is not None and (not isinstance(value, str) or len(value) > 512)
        for value in safe.values()
    ):
        raise TellerError("invalid_response")
    if safe["last_four"] and not re.fullmatch(r"\d{4}", safe["last_four"]):
        raise TellerError("invalid_response")
    safe.update(
        id=account_id,
        enrollment_id=identity(row.get("enrollment_id"), "enr"),
        currency=currency,
        institution=institution,
    )
    links = row.get("links") or {}
    if not isinstance(links, dict):
        raise TellerError("invalid_response")
    safe["capabilities"] = {}
    for resource in ("transactions", "balances"):
        link = links.get(resource)
        parsed = urlsplit(link) if isinstance(link, str) else None
        safe["capabilities"][resource] = bool(
            parsed
            and parsed.scheme == "https"
            and parsed.netloc == "api.teller.io"
            and parsed.path == f"/accounts/{account_id}/{resource}"
            and not parsed.query
            and not parsed.fragment
        )
    return safe


class TellerClient:
    def __init__(self, access_token):
        if (
            not isinstance(access_token, str)
            or not access_token
            or len(access_token) > 1024
            or any(c.isspace() for c in access_token)
        ):
            raise TellerError("invalid_credentials")
        self._token = access_token
        self._tls = tls_context()

    async def _get(self, resource, *, account_id=None, params=None):
        if resource == "accounts" and account_id is None:
            path = "/accounts"
        elif resource in {"transactions", "balances"}:
            path = f"/accounts/{identity(account_id, 'acc')}/{resource}"
        else:
            raise TellerError("invalid_resource")
        try:
            async with (
                httpx.AsyncClient(verify=self._tls, timeout=20, follow_redirects=False) as client,
                client.stream(
                    "GET", BASE + path, params=params, auth=(self._token, "")
                ) as response,
            ):
                if response.status_code in {401, 403}:
                    raise TellerError("authentication")
                if response.status_code == 404:
                    raise TellerError("not_found")
                if response.status_code == 429:
                    delay = response.headers.get("retry-after", "60")
                    raise TellerError(
                        "rate_limited", min(max(int(delay), 1), 3600) if delay.isdigit() else 60
                    )
                if response.status_code != 200:
                    raise TellerError()
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES:
                        raise TellerError("response_too_large")
            return json.loads(raw)
        except TellerError:
            raise
        except Exception:
            raise TellerError() from None

    async def get_accounts(self):
        rows = await self._get("accounts")
        if not isinstance(rows, list) or len(rows) > 100:
            raise TellerError("invalid_response")
        facts = [account_facts(row) for row in rows]
        if len({row["id"] for row in facts}) != len(facts):
            raise TellerError("invalid_response")
        return facts

    async def get_transactions(self, account_id, *, start_date, end_date, from_id=None):
        params = {"count": PAGE_SIZE, "start_date": start_date, "end_date": end_date}
        if from_id:
            params["from_id"] = identity(from_id, "txn")
        rows = await self._get("transactions", account_id=account_id, params=params)
        if (
            not isinstance(rows, list)
            or len(rows) > PAGE_SIZE
            or any(not isinstance(row, dict) for row in rows)
        ):
            raise TellerError("invalid_response")
        ids = [identity(row.get("id"), "txn") for row in rows]
        if len(set(ids)) != len(ids) or from_id in ids:
            raise TellerError("invalid_pagination")
        return rows

    async def get_balances(self, account_id):
        row = await self._get("balances", account_id=account_id)
        if not isinstance(row, dict) or row.get("account_id") != account_id:
            raise TellerError("invalid_response")
        result = {
            "account_id": account_id,
            "ledger": decimal_value(row.get("ledger"), nullable=True),
            "available": decimal_value(row.get("available"), nullable=True),
        }
        if result["ledger"] is None and result["available"] is None:
            raise TellerError("invalid_response")
        return result
