#!/usr/bin/env python3
"""Isolated one-Item Plaid read-only spike. No Hermione imports or database."""

import argparse
import copy
import fcntl
import hmac
import json
import os
import re
import secrets
import tempfile
import time
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
from cryptography.fernet import Fernet
from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
CDN = "https://cdn.plaid.com/link/v2/stable/link-initialize.js"
HOSTS = {"sandbox": "https://sandbox.plaid.com", "production": "https://production.plaid.com"}
READS = {
    "/link/token/create",
    "/item/public_token/exchange",
    "/accounts/get",
    "/transactions/sync",
}
MAX_BYTES = 2 * 1024 * 1024


class SpikeError(Exception):
    pass


def require(condition, code="invalid_response"):
    if not condition:
        raise SpikeError(code)


def dump(value):
    return json.dumps(
        value,
        default=lambda v: format(v, "f") if isinstance(v, Decimal) else str(v),
        allow_nan=False,
    )


def private_write(path, content):
    fd, temporary = tempfile.mkstemp(prefix=".plaid-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def claim_lock(folder):
    folder = Path(folder).expanduser()
    require(not folder.is_symlink(), "unsafe_state_directory")
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(folder.stat().st_uid == os.getuid(), "unsafe_state_directory")
    os.chmod(folder, 0o700)
    fd = os.open(folder / "process.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        require(
            os.fstat(fd).st_uid == os.getuid() and not os.fstat(fd).st_mode & 0o077,
            "unsafe_state_permissions",
        )
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise SpikeError("spike_already_running_for_this_state_directory") from None
    except BaseException:
        os.close(fd)
        raise
    return fd


class Store:
    def __init__(self, folder, environment, client_id):
        folder = Path(folder).expanduser()
        require(not folder.is_symlink(), "unsafe_state_directory")
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        os.chmod(folder, 0o700)
        key_path = folder / "encryption.key"
        self.path = folder / f"{environment}.fernet"
        for path in (key_path, self.path):
            require(not path.is_symlink(), "unsafe_state_file")
            if path.exists():
                require(
                    path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077,
                    "unsafe_state_permissions",
                )
        if not key_path.exists():
            require(not self.path.exists(), "missing_encryption_key")
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as file:
                file.write(Fernet.generate_key())
                file.flush()
                os.fsync(file.fileno())
        self.cipher = Fernet(key_path.read_bytes())
        self.data = {
            "environment": environment,
            "client_id": client_id,
            "user_id": "hermione-plaid-spike-" + uuid.uuid4().hex,
            "transactions": {},
            "observations": [],
            "cursor": None,
        }
        if self.path.exists():
            try:
                self.data = json.loads(self.cipher.decrypt(self.path.read_bytes()))
            except Exception:
                raise SpikeError("state_decryption_failed") from None
            require(
                self.data["environment"] == environment and self.data["client_id"] == client_id,
                "state_identity_changed",
            )

    def save(self, data=None):
        value = self.data if data is None else data
        require(len(dump(value).encode()) <= 20 * MAX_BYTES, "state_limit")
        private_write(self.path, self.cipher.encrypt(dump(value).encode()))
        self.data = value


class Plaid:
    def __init__(self, environment, client_id, secret):
        require(environment in HOSTS and client_id and secret, "credentials_required")
        self.environment, self.client_id, self.secret = environment, client_id, secret

    def call(self, path, payload):
        allowed = path in READS or (
            self.environment == "sandbox" and path == "/sandbox/public_token/create"
        )
        require(allowed, "endpoint_not_allowed")
        try:
            with (
                httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client,
                client.stream(
                    "POST",
                    HOSTS[self.environment] + path,
                    headers={"Plaid-Version": "2020-09-14"},
                    json={**payload, "client_id": self.client_id, "secret": self.secret},
                ) as response,
            ):
                raw = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    raw.extend(chunk)
                    require(len(raw) <= MAX_BYTES, "response_limit")
                value = json.loads(raw, parse_float=Decimal)
                require(isinstance(value, dict))
                if response.status_code != 200:
                    code = value.get("error_code", "provider_error")
                    raise SpikeError(
                        code
                        if isinstance(code, str) and re.fullmatch(r"[A-Z_]{1,80}", code)
                        else "provider_error"
                    )
                return value
        except SpikeError:
            raise
        except Exception:
            raise SpikeError("provider_unreachable_or_invalid_response") from None


def money(value):
    require(isinstance(value, (Decimal, int)) and not isinstance(value, bool), "invalid_amount")
    value = Decimal(value)
    require(value.is_finite() and len(str(value)) <= 64, "invalid_amount")
    return format(value, "f")


def text(value, limit=512, nullable=False):
    if nullable and value is None:
        return None
    require(isinstance(value, str) and len(value) <= limit)
    return value


def normalize(row, account_id):
    require(
        isinstance(row, dict) and row.get("account_id") == account_id, "account_scope_mismatch"
    )
    amount = money(row.get("amount"))
    require(type(row.get("pending")) is bool)
    occurred = text(row.get("date"), 10)
    try:
        require(date.fromisoformat(occurred).isoformat() == occurred)
    except ValueError:
        raise SpikeError("invalid_date") from None
    currency = row.get("iso_currency_code")
    require(currency is None or isinstance(currency, str) and re.fullmatch(r"[A-Z]{3}", currency))
    return {
        "transaction_id": text(row.get("transaction_id"), 256),
        "account_id": account_id,
        "date": occurred,
        "authorized_date": text(row.get("authorized_date"), 10, nullable=True),
        "description": text(row.get("original_description") or row.get("name"), 4096),
        "merchant": text(row.get("merchant_name"), nullable=True),
        "pending": row["pending"],
        "pending_transaction_id": text(row.get("pending_transaction_id"), 256, nullable=True),
        "provider_amount": amount,
        "account_holder_amount": format(Decimal(amount).copy_negate(), "f"),
        "currency": currency,
        "unofficial_currency": text(row.get("unofficial_currency_code"), 64, nullable=True),
        "removed": False,
    }


class Experiment:
    def __init__(self, client, store):
        self.client, self.store = client, store

    def link(self):
        state = self.store.data
        require(
            not state.get("access_token") and not state.get("exchange_started"),
            "connection_already_exists_or_exchange_uncertain",
        )
        saved = state.get("link_session")
        if saved and saved["expires_at"] > time.time() + 30:
            return {"link_token": saved["token"]}
        result = self.client.call(
            "/link/token/create",
            {
                "user": {"client_user_id": state["user_id"]},
                "client_name": "Hermione isolated Plaid spike",
                "products": ["transactions"],
                "transactions": {"days_requested": 30},
                "country_codes": ["US"],
                "language": "en",
            },
        )
        require(isinstance(result.get("link_token"), str))
        expires = datetime.fromisoformat(result["expiration"].replace("Z", "+00:00")).timestamp()
        state["link_session"] = {"token": result["link_token"], "expires_at": expires}
        self.store.save()
        return {"link_token": result["link_token"]}

    def exchange(self, public_token):
        state = self.store.data
        require(
            not state.get("access_token") and not state.get("exchange_started"),
            "connection_already_exists_or_exchange_uncertain",
        )
        require(
            isinstance(public_token, str)
            and public_token.startswith("public-")
            and len(public_token) < 2048,
            "invalid_public_token",
        )
        # Persist before crossing the one-use boundary. On an ambiguous failure,
        # stop rather than risk losing an Item and consuming another free slot.
        state["exchange_started"] = True
        self.store.save()
        result = self.client.call("/item/public_token/exchange", {"public_token": public_token})
        require(
            isinstance(result.get("access_token"), str) and isinstance(result.get("item_id"), str)
        )
        state.update(
            access_token=result["access_token"], item_id=result["item_id"], exchange_started=False
        )
        state.pop("link_session", None)
        self.store.save()
        return self.accounts()

    def accounts(self):
        state = self.store.data
        require(bool(state.get("access_token")), "connect_first")
        result = self.client.call("/accounts/get", {"access_token": state["access_token"]})
        rows = result.get("accounts")
        require(isinstance(rows, list) and len(rows) <= 100)
        accounts = []
        for row in rows:
            # Never retain account/routing numbers. Balances here may be cached.
            accounts.append(
                {
                    "account_id": text(row.get("account_id"), 256),
                    "name": text(row.get("name")),
                    "mask": text(row.get("mask"), 8, nullable=True),
                    "type": text(row.get("type"), 64),
                    "subtype": text(row.get("subtype"), 64, nullable=True),
                    "balance": money(row["balances"]["current"])
                    if row.get("balances", {}).get("current") is not None
                    else None,
                    "currency": row.get("balances", {}).get("iso_currency_code"),
                }
            )
        require(len({r["account_id"] for r in accounts}) == len(accounts))
        state["accounts"] = accounts
        self.store.save()
        return self.public()

    def choose(self, account_id):
        state = self.store.data
        require(not state.get("selected") or state["selected"] == account_id, "one_account_spike")
        require(
            any(
                r["account_id"] == account_id and r["type"] in {"depository", "credit", "loan"}
                for r in state.get("accounts", [])
            ),
            "invalid_account_selection",
        )
        state["selected"] = account_id
        self.store.save()
        return self.sync()

    def sync(self):
        old = self.store.data
        require(bool(old.get("access_token") and old.get("selected")), "select_account_first")
        started = time.monotonic()
        for attempt in range(2):
            staged = copy.deepcopy(old)
            cursor = old.get("cursor")
            counts = {"added": 0, "modified": 0, "removed": 0}
            try:
                for _ in range(10):
                    require(time.monotonic() - started < 100, "sync_deadline")
                    result = self.client.call(
                        "/transactions/sync",
                        {
                            "access_token": old["access_token"],
                            "count": 100,
                            **({"cursor": cursor} if cursor else {}),
                            "options": {
                                "account_id": old["selected"],
                                "include_original_description": True,
                            },
                        },
                    )
                    require(
                        type(result.get("has_more")) is bool
                        and isinstance(result.get("next_cursor"), str)
                    )
                    for kind in counts:
                        rows = result.get(kind)
                        require(isinstance(rows, list) and len(rows) <= 100)
                        counts[kind] += len(rows)
                        for row in rows:
                            if kind == "removed":
                                transaction_id = text(row.get("transaction_id"), 256)
                                require(
                                    row.get("account_id", old["selected"]) == old["selected"],
                                    "account_scope_mismatch",
                                )
                                prior = staged["transactions"].get(
                                    transaction_id, {"transaction_id": transaction_id}
                                )
                                staged["transactions"][transaction_id] = {**prior, "removed": True}
                                observation = {"transaction_id": transaction_id, "removed": True}
                            else:
                                observation = normalize(row, old["selected"])
                                staged["transactions"][observation["transaction_id"]] = observation
                            staged["observations"].append(
                                {
                                    "kind": kind,
                                    "facts": observation,
                                    "request_id": result.get("request_id"),
                                }
                            )
                    require(
                        result["next_cursor"] != cursor or not result["has_more"], "stuck_cursor"
                    )
                    cursor = result["next_cursor"]
                    if not result["has_more"]:
                        staged.update(
                            cursor=cursor,
                            last_sync={
                                **counts,
                                "update_status": result.get(
                                    "transactions_update_status", "UNKNOWN"
                                ),
                                "checked_at": datetime.now(UTC).isoformat(),
                                "completed": True,
                            },
                        )
                        self.store.save(staged)
                        return self.public()
                raise SpikeError("page_limit_no_checkpoint_committed")
            except SpikeError as exc:
                if str(exc) != "TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION" or attempt:
                    raise
                # Entire batch replays from its original cursor, not page N.
        raise SpikeError("sync_failed")

    def public(self):
        state = self.store.data
        return {
            "environment": self.client.environment,
            "connected": bool(state.get("access_token")),
            "exchange_uncertain": bool(state.get("exchange_started")),
            "accounts": state.get("accounts", []),
            "selected": state.get("selected"),
            "last_sync": state.get("last_sync"),
            "observation_count": len(state["observations"]),
            "transaction_count": sum(
                not row.get("removed") for row in state["transactions"].values()
            ),
            "preview": list(state["transactions"].values())[-10:],
        }


def serve(experiment, port):
    capability = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *args):
            pass

        def respond(self, status, value, mime="application/json"):
            payload = value.encode() if isinstance(value, str) else dump(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self' https://cdn.plaid.com; "
                "frame-src https://cdn.plaid.com; connect-src 'self' "
                "https://sandbox.plaid.com https://production.plaid.com; "
                "style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; "
                "form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(payload)

        def trusted(self):
            origin = f"http://127.0.0.1:{self.server.server_port}"
            require(self.headers.get("Host") == origin.removeprefix("http://"), "invalid_host")
            require(self.headers.get("Origin") in {None, origin}, "invalid_origin")
            require(
                hmac.compare_digest(self.headers.get("X-Spike-Key", ""), capability),
                "local_capability_required",
            )

        def do_GET(self):
            if self.path in {"/", "/app.js"}:
                name = "index.html" if self.path == "/" else "app.js"
                return self.respond(
                    200,
                    (HERE / name).read_text(),
                    "text/html; charset=utf-8"
                    if name.endswith("html")
                    else "application/javascript",
                )
            try:
                self.trusted()
                require(self.path == "/status", "not_found")
                self.respond(200, experiment.public())
            except SpikeError as exc:
                self.respond(400, {"error": str(exc)})

        def do_POST(self):
            try:
                self.trusted()
                size = int(self.headers.get("Content-Length", "0"))
                require(0 <= size <= 4096, "request_limit")
                body = json.loads(self.rfile.read(size) or b"{}")
                require(isinstance(body, dict), "invalid_request")
                if self.path == "/link":
                    result = experiment.link()
                elif self.path == "/exchange":
                    result = experiment.exchange(body.get("public_token"))
                elif self.path == "/accounts":
                    result = experiment.accounts()
                elif self.path == "/select":
                    result = experiment.choose(body.get("account_id"))
                elif self.path == "/sync":
                    result = experiment.sync()
                else:
                    raise SpikeError("not_found")
                self.respond(200, result)
            except SpikeError as exc:
                self.respond(400, {"error": str(exc)})
            except Exception:
                self.respond(400, {"error": "local_operation_failed"})

    server = HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 1
    print(
        f"Open the isolated spike: http://127.0.0.1:{server.server_port}/#{capability}", flush=True
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "serve", "sandbox-smoke", "status"])
    parser.add_argument("--environment", choices=HOSTS, default="sandbox")
    parser.add_argument("--env-file", type=Path, default=HERE.parents[1] / ".env")
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path.home() / "Library/Application Support/Hermione/Spikes/Plaid",
    )
    parser.add_argument("--port", type=int, default=43331)
    parser.add_argument("--trial-approved", action="store_true")
    args = parser.parse_args()
    lock_fd = None
    try:
        if args.environment == "production":
            require(args.trial_approved, "confirm_free_trial_in_dashboard_first")
        values = dotenv_values(args.env_file)
        client = Plaid(
            args.environment,
            values.get("PLAID_CLIENT_ID"),
            values.get("PLAID_" + args.environment.upper() + "_SECRET"),
        )
        lock_fd = claim_lock(args.state_dir)
        store = Store(args.state_dir, args.environment, client.client_id)
        experiment = Experiment(client, store)
        if args.command == "serve":
            serve(experiment, args.port)
        elif args.command == "status":
            status = experiment.public()
            print(
                dump(
                    {
                        k: status[k]
                        for k in (
                            "environment",
                            "connected",
                            "exchange_uncertain",
                            "transaction_count",
                            "observation_count",
                            "last_sync",
                        )
                    }
                )
            )
        elif args.command == "check":
            with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as http:
                response = http.get(CDN)
                require(
                    response.status_code == 200
                    and "javascript" in response.headers.get("content-type", ""),
                    "browser_sdk_unavailable",
                )
            if not store.data.get("access_token"):
                experiment.link()
            else:
                experiment.accounts()
            print("PASS: official browser SDK and authenticated Plaid API are reachable")
        else:
            require(args.environment == "sandbox", "sandbox_only")
            if not store.data.get("access_token"):
                result = client.call(
                    "/sandbox/public_token/create",
                    {"institution_id": "ins_109508", "initial_products": ["transactions"]},
                )
                experiment.exchange(result["public_token"])
            experiment.accounts()
            account = next((r for r in store.data["accounts"] if r["type"] == "depository"), None)
            require(account is not None, "no_sandbox_depository_account")
            experiment.choose(account["account_id"])
            print(
                dump(
                    {
                        k: v
                        for k, v in experiment.public().items()
                        if k not in {"preview", "accounts", "selected"}
                    }
                )
            )
    except SpikeError as exc:
        parser.exit(1, f"Plaid spike: {exc}\n")
    except Exception:
        parser.exit(1, "Plaid spike: local_configuration_or_state_error\n")
    finally:
        if lock_fd is not None:
            os.close(lock_fd)


if __name__ == "__main__":
    main()
