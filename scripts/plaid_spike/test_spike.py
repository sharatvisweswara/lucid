import copy
import json
import os
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import httpx
from spike import Experiment, Plaid, SpikeError, Store, claim_lock, money, normalize


def transaction(key="t1", **changes):
    return {
        "transaction_id": key,
        "account_id": "a1",
        "date": "2026-11-25",
        "amount": Decimal("22.99"),
        "pending": True,
        "name": "Fixture Merchant",
        "iso_currency_code": "USD",
        **changes,
    }


def page(cursor="c1", more=False, added=None, modified=None, removed=None):
    return {
        "added": added or [],
        "modified": modified or [],
        "removed": removed or [],
        "next_cursor": cursor,
        "has_more": more,
        "transactions_update_status": "HISTORICAL_UPDATE_COMPLETE",
        "request_id": "fixture-request",
    }


class Client:
    environment = "sandbox"

    def __init__(self, replies):
        self.replies, self.calls = iter(replies), []

    def call(self, path, payload):
        self.calls.append((path, payload))
        result = next(self.replies)
        if isinstance(result, Exception):
            raise result
        return result


class SpikeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name, "sandbox", "fixture-client")
        self.store.data.update(
            access_token="access-fixture-secret", item_id="fixture-item", selected="a1"
        )
        self.store.save()

    def test_exact_major_amount_and_direction_currency_unknown(self):
        facts = normalize(transaction(), "a1")
        self.assertEqual(facts["provider_amount"], "22.99")
        self.assertEqual(facts["account_holder_amount"], "-22.99")
        self.assertEqual(
            normalize(transaction(amount=Decimal("-22.99")), "a1")["account_holder_amount"],
            "22.99",
        )
        self.assertIsNone(normalize(transaction(iso_currency_code=None), "a1")["currency"])
        for value in (22.99, True, "22.99", Decimal("NaN"), Decimal("Infinity")):
            with self.subTest(value=value), self.assertRaises(SpikeError):
                money(value)

    def test_other_account_is_not_admitted(self):
        with self.assertRaisesRegex(SpikeError, "account_scope"):
            normalize(transaction(account_id="foreign"), "a1")

    def test_only_one_process_can_use_state_at_a_time(self):
        fd = claim_lock(self.temp.name)
        try:
            with self.assertRaisesRegex(SpikeError, "already_running"):
                claim_lock(self.temp.name)
        finally:
            os.close(fd)
        os.close(claim_lock(self.temp.name))

    def test_state_encrypted_private_restart_and_identity(self):
        self.assertNotIn(b"access-fixture-secret", self.store.path.read_bytes())
        self.assertEqual(self.store.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual((Path(self.temp.name) / "encryption.key").stat().st_mode & 0o777, 0o600)
        saved = Store(self.temp.name, "sandbox", "fixture-client")
        self.assertEqual(saved.data["access_token"], "access-fixture-secret")
        with self.assertRaisesRegex(SpikeError, "identity_changed"):
            Store(self.temp.name, "sandbox", "other-client")
        os.chmod(self.store.path, 0o644)
        with self.assertRaisesRegex(SpikeError, "permissions"):
            Store(self.temp.name, "sandbox", "fixture-client")

    def test_atomic_write_failure_keeps_last_checkpoint(self):
        before = self.store.path.read_bytes()
        with (
            patch("spike.os.replace", side_effect=OSError("fixture disk failure")),
            self.assertRaises(OSError),
        ):
            self.store.save({**self.store.data, "cursor": "unsaved"})
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertIsNone(self.store.data["cursor"])

    def test_partial_batch_failure_does_not_advance_cursor_or_rows(self):
        client = Client([page("c1", True, [transaction()]), SpikeError("RATE_LIMIT_EXCEEDED")])
        before = copy.deepcopy(self.store.data)
        with self.assertRaisesRegex(SpikeError, "RATE_LIMIT"):
            Experiment(client, self.store).sync()
        self.assertEqual(self.store.data, before)
        self.assertEqual(Store(self.temp.name, "sandbox", "fixture-client").data, before)

    def test_mutation_restarts_entire_batch_and_commits_once(self):
        client = Client(
            [
                page("discard", True, [transaction("discard")]),
                SpikeError("TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION"),
                page("complete", False, [transaction("kept")]),
            ]
        )
        Experiment(client, self.store).sync()
        self.assertEqual(set(self.store.data["transactions"]), {"kept"})
        self.assertEqual(len(self.store.data["observations"]), 1)
        self.assertNotIn("cursor", client.calls[0][1])
        self.assertNotIn("cursor", client.calls[2][1])
        self.assertTrue(all(r[1]["options"]["account_id"] == "a1" for r in client.calls))

    def test_modified_removed_pending_lineage_and_replay(self):
        client = Client(
            [
                page("c1", added=[transaction("pending")]),
                page(
                    "c2",
                    added=[transaction("posted", pending=False, pending_transaction_id="pending")],
                    removed=[{"transaction_id": "pending"}],
                ),
                page(
                    "c3", modified=[transaction("posted", pending=False, amount=Decimal("23.49"))]
                ),
                page("c3"),
            ]
        )
        experiment = Experiment(client, self.store)
        for _ in range(4):
            experiment.sync()
        rows = self.store.data["transactions"]
        self.assertTrue(rows["pending"]["removed"])
        self.assertEqual(rows["posted"]["provider_amount"], "23.49")
        self.assertEqual(
            self.store.data["observations"][1]["facts"]["pending_transaction_id"], "pending"
        )
        self.assertEqual(experiment.public()["transaction_count"], 1)
        self.assertEqual(len(self.store.data["observations"]), 4)
        self.assertEqual(client.calls[-1][1]["cursor"], "c3")

    def test_empty_not_ready_is_not_complete_history(self):
        result = page("waiting")
        result["transactions_update_status"] = "NOT_READY"
        value = Experiment(Client([result]), self.store).sync()
        self.assertEqual(value["last_sync"]["update_status"], "NOT_READY")
        self.assertEqual(value["transaction_count"], 0)

    def test_public_status_has_no_access_token_or_link_token(self):
        self.store.data["link_session"] = {"token": "link-fixture-secret"}
        value = json.dumps(Experiment(Client([]), self.store).public())
        self.assertNotIn("access-fixture-secret", value)
        self.assertNotIn("link-fixture-secret", value)

    def test_uncertain_exchange_persists_and_refuses_new_items(self):
        self.store.data.pop("access_token")
        experiment = Experiment(Client([SpikeError("network_ambiguous")]), self.store)
        with self.assertRaisesRegex(SpikeError, "network_ambiguous"):
            experiment.exchange("public-fixture")
        saved = Store(self.temp.name, "sandbox", "fixture-client")
        self.assertTrue(saved.data["exchange_started"])
        with self.assertRaisesRegex(SpikeError, "uncertain"):
            experiment.exchange("public-second")
        with self.assertRaisesRegex(SpikeError, "uncertain"):
            experiment.link()

    def test_successful_exchange_saved_before_account_read_failure(self):
        self.store.data.pop("access_token")
        client = Client(
            [
                {"access_token": "access-new", "item_id": "item-new"},
                SpikeError("ITEM_LOGIN_REQUIRED"),
            ]
        )
        with self.assertRaisesRegex(SpikeError, "ITEM_LOGIN"):
            Experiment(client, self.store).exchange("public-fixture")
        state = Store(self.temp.name, "sandbox", "fixture-client").data
        self.assertEqual(state["access_token"], "access-new")
        self.assertFalse(state["exchange_started"])

    def test_selected_account_cannot_silently_change(self):
        with self.assertRaisesRegex(SpikeError, "one_account"):
            Experiment(Client([]), self.store).choose("different")

    def test_http_contract_and_error_redaction(self):
        calls = []
        real_client = httpx.Client

        def handle(request):
            calls.append(request)
            return httpx.Response(
                403,
                json={
                    "error_code": "INVALID_API_KEYS",
                    "error_message": "secret-should-not-appear",
                },
            )

        with (
            patch(
                "spike.httpx.Client",
                side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw),
            ),
            self.assertRaisesRegex(SpikeError, "^INVALID_API_KEYS$"),
        ):
            Plaid("sandbox", "client", "secret").call("/accounts/get", {})
        self.assertEqual(str(calls[0].url), "https://sandbox.plaid.com/accounts/get")
        self.assertEqual(json.loads(calls[0].content)["secret"], "secret")

    def test_redirect_not_followed_and_money_not_float(self):
        real_client = httpx.Client
        responses = iter(
            [
                httpx.Response(302, headers={"location": "https://elsewhere.invalid"}, text=""),
                httpx.Response(200, text='{"amount":22.99}'),
            ]
        )
        calls = []

        def handle(request):
            calls.append(request)
            return next(responses)

        with patch(
            "spike.httpx.Client",
            side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw),
        ):
            with self.assertRaises(SpikeError):
                Plaid("sandbox", "client", "secret").call("/accounts/get", {})
            value = Plaid("sandbox", "client", "secret").call("/accounts/get", {})
        self.assertEqual(len(calls), 2)
        self.assertEqual(value["amount"], Decimal("22.99"))

    def test_writes_and_sandbox_calls_on_production_refused(self):
        client = Plaid("production", "client", "secret")
        for path in (
            "/transfer/create",
            "/transactions/refresh",
            "/item/remove",
            "/sandbox/public_token/create",
        ):
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(SpikeError, "endpoint_not_allowed"),
            ):
                client.call(path, {})


if __name__ == "__main__":
    unittest.main()
