"""Observation-only integration tests; all inference uses controlled stubs."""

import asyncio
import json
import uuid
from dataclasses import asdict
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import text

import hermione.db as db_mod
from hermione.config import Settings, settings
from hermione.db import async_session
from hermione.decisions import service as decisions
from hermione.ingest.streams import triage
from hermione.models.knowledge import EmailTriageConfig, StreamKind, StreamTriageLedger
from hermione.models.knowledge import TriageDisposition as Disposition
from hermione.streams import service as streams
from hermione.triage.service import get_ledger_entries, write_ledger_entry


def decider(index=1):
    return {
        "id": f"local{index}",
        "kind": "ollama",
        "model": f"fixture{index}",
        "revision": "fixture-revision",
        "base_url": "http://127.0.0.1:11434",
    }


def message(body="A synthetic status update."):
    msg = EmailMessage()
    msg["From"] = "Sender <sender@example.com>"
    msg["Subject"] = "Synthetic update"
    msg["Message-ID"] = "<shadow-fixture@example.com>"
    msg.set_content(body)
    return msg


@pytest.fixture
def shadow(monkeypatch):
    monkeypatch.setattr(settings, "decision_shadow_enabled", True)
    monkeypatch.setattr(settings, "decision_shadow_deciders", [decider()])
    monkeypatch.setattr(settings, "decision_shadow_timeout_seconds", 1.0)
    monkeypatch.setattr(settings, "decision_shadow_language", "und")
    classifier = AsyncMock(return_value=triage.TriageScores(0.8, 0.7, 0.1, 0.6))
    monkeypatch.setattr(triage, "_classify", classifier)
    return classifier


async def test_disabled_preserves_baseline_without_additional_calls(monkeypatch, shadow):
    monkeypatch.setattr(settings, "decision_shadow_enabled", False)
    evaluate = AsyncMock()
    monkeypatch.setattr(decisions, "evaluate_shadow", evaluate)
    result = await triage.triage_email_message(message(), None)
    shadow.assert_awaited_once()
    evaluate.assert_not_called()
    assert result.shadow_decision is None
    assert result.disposition == Disposition.quarantined
    assert result.scores == triage.TriageScores(0.8, 0.7, 0.1, 0.6)
    assert result.labels == ["promotional", "urgent", "informational"]
    assert result.classifier_version == triage.CLASSIFIER_VERSION


@pytest.mark.parametrize("path", ["deny", "allow", "bulk", "no_classifier"])
async def test_rule_order_and_no_classifier_remain_inference_free(path, monkeypatch, shadow):
    cfg = EmailTriageConfig(
        allow_senders=[],
        deny_senders=[],
        allow_domains=[],
        deny_domains=[],
        drop_bulk=True,
        run_classifier=True,
    )
    msg = message()
    msg["List-Unsubscribe"] = "<https://example.com/unsubscribe>"
    if path == "deny":
        cfg.deny_senders = cfg.allow_senders = ["sender@example.com"]
    elif path == "allow":
        cfg.allow_senders = ["sender@example.com"]
    elif path == "no_classifier":
        cfg.drop_bulk = cfg.run_classifier = False
    evaluate = AsyncMock()
    monkeypatch.setattr(decisions, "evaluate_shadow", evaluate)
    result = await triage.triage_email_message(msg, cfg)
    assert (
        result.decided_by_rule
        == {
            "deny": "deny_sender",
            "allow": "allow_sender",
            "bulk": "bulk_header:list_unsubscribe",
            "no_classifier": "no_classifier",
        }[path]
    )
    shadow.assert_not_called()
    evaluate.assert_not_called()
    assert result.shadow_decision is None


@pytest.mark.parametrize("count", [1, 3])
async def test_single_and_multiple_deciders_attach_separate_report(count, monkeypatch, shadow):
    configs = [decider(i) for i in range(count)]
    monkeypatch.setattr(settings, "decision_shadow_deciders", configs)
    report = {"version": 1, "status": "ok", "configured_ids": [c["id"] for c in configs]}
    evaluate = AsyncMock(return_value=report)
    monkeypatch.setattr(decisions, "evaluate_shadow", evaluate)
    result = await triage.triage_email_message(message(), None)
    assert result.shadow_decision is report
    assert asdict(result)["shadow_decision"] == report
    assert result.disposition == Disposition.quarantined
    assert result.decided_by_rule == "classifier:promotional>=0.60"
    evaluate.assert_awaited_once_with(
        subject="Synthetic update",
        sender="Sender <sender@example.com>",
        body="A synthetic status update.\n",
        deciders=configs,
        timeout_seconds=1.0,
        language="und",
        body_truncated=False,
    )


@pytest.mark.parametrize("count", [1, 3])
async def test_core_ensemble_integration_with_controlled_adapter(count, monkeypatch, shadow):
    from hermione.decisions.contract import OLLAMA_SEMANTICS

    configs = [decider(i) for i in range(count)]
    monkeypatch.setattr(settings, "decision_shadow_deciders", configs)

    async def infer(config, payload):
        assert payload["body_truncated"] is False
        return {
            "status": "ok",
            "semantics": OLLAMA_SEMANTICS,
            "revision": config.revision,
            "scores": {label: 0.1 for label in decisions.LABELS},
        }

    infer_mock = AsyncMock(side_effect=infer)
    monkeypatch.setattr(decisions.adapters, "ollama", infer_mock)
    result = await triage.triage_email_message(message(), None)
    report = result.shadow_decision
    assert report["configured_ids"] == [c["id"] for c in configs]
    assert report["participating_ids"] == report["configured_ids"]
    assert report["coverage"]["complete"] is True
    assert report["labels"]["promotional"]["decision"] == "no"
    assert report["labels"]["promotional"]["no"] == count
    assert result.disposition == Disposition.quarantined  # Baseline says promotional.
    assert result.scores.promotional == 0.8
    assert infer_mock.await_count == count
    stored = json.dumps(report)
    for source in ("A synthetic status update", "Sender <sender@example.com>", "base_url"):
        assert source not in stored


@pytest.mark.parametrize("promotional", [0.1, 0.9])
@pytest.mark.parametrize("failure", ["error", "timeout"])
async def test_shadow_failure_keeps_original_disposition(
    promotional,
    failure,
    monkeypatch,
    shadow,
    caplog,
):
    scores = triage.TriageScores(promotional, 0.7, 0.8, 0.9)
    shadow.return_value = scores
    if failure == "error":
        evaluate = AsyncMock(side_effect=RuntimeError("secret source argv"))
    else:

        async def hang(**kwargs):
            await asyncio.Event().wait()

        evaluate = AsyncMock(side_effect=hang)
        monkeypatch.setattr(settings, "decision_shadow_timeout_seconds", 0.01)
    monkeypatch.setattr(decisions, "evaluate_shadow", evaluate)
    result = await triage.triage_email_message(message(), None)
    assert result.disposition == (
        Disposition.indexed if promotional < 0.6 else Disposition.quarantined
    )
    assert result.scores is scores
    assert result.labels == triage._derive_labels(scores)
    assert result.classifier_version == triage.CLASSIFIER_VERSION
    assert result.shadow_decision["status"] == "unknown"
    assert "secret" not in json.dumps(result.shadow_decision) + caplog.text


async def test_shadow_cancellation_propagates(monkeypatch, shadow):
    monkeypatch.setattr(
        decisions, "evaluate_shadow", AsyncMock(side_effect=asyncio.CancelledError)
    )
    with pytest.raises(asyncio.CancelledError):
        await triage.triage_email_message(message(), None)


@pytest.mark.parametrize("kind", ["long", "multipart", "html", "encoding", "header"])
async def test_shadow_preserves_incomplete_evidence(kind, monkeypatch, shadow):
    msg = message("x" * 2100 if kind == "long" else "short")
    if kind == "multipart":
        msg.make_mixed()
        extra = EmailMessage()
        extra.set_content("y" * 2100)
        msg.attach(extra)
    elif kind == "html":
        msg = message()
        msg.set_content("<p>HTML only</p>", subtype="html")
    elif kind == "encoding":
        msg.set_payload(b"\xff\xfe")
        msg.set_type("text/plain")
        del msg["Content-Transfer-Encoding"]
    elif kind == "header":
        msg.replace_header("Subject", "s" * 600)
    evaluate = AsyncMock(return_value={"version": 1, "status": "incomplete_evidence"})
    monkeypatch.setattr(decisions, "evaluate_shadow", evaluate)
    await triage.triage_email_message(msg, None)
    payload = evaluate.call_args.kwargs
    assert payload["body_truncated"] is True
    assert len(payload["body"]) <= 2000
    assert len(payload["subject"]) <= 512
    assert len(payload["sender"]) <= 320
    if kind != "header":
        assert "[TRUNCATED: incomplete email evidence]" in payload["body"]


def test_plain_parts_combined_and_attachments_excluded():
    msg = message("one")
    msg.make_mixed()
    extra = EmailMessage()
    extra.set_content("two")
    msg.attach(extra)
    msg.add_attachment("secret attachment" * 200, filename="private.txt")
    body, incomplete = triage._shadow_body_excerpt(msg)
    assert body == "one\n\ntwo\n"
    assert not incomplete


def test_settings_defaults_valid_json_and_sanitized_invalid_config(tmp_path, monkeypatch):
    default = Settings(_env_file=None)
    assert not default.decision_shadow_enabled
    assert default.decision_shadow_deciders == []
    assert default.decision_shadow_language == "und"
    monkeypatch.setenv("DECISION_SHADOW_DECIDERS", json.dumps([decider()]))
    monkeypatch.setenv("DECISION_SHADOW_ENABLED", "true")
    loaded = Settings(_env_file=None)
    assert loaded.decision_shadow_enabled
    assert loaded.decision_shadow_deciders[0]["id"] == "local1"
    assert "fixture-revision" not in repr(loaded)
    for configs in ([], [decider(), decider()], [{"command": ["secret-command"]}]):
        with pytest.raises(ValidationError) as error:
            Settings(_env_file=None, decision_shadow_deciders=configs)
        assert "secret-command" not in str(error.value)
    for timeout in (0, -1, 121, float("inf"), float("nan")):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, decision_shadow_timeout_seconds=timeout)
    # Optional disabled configurations are still validated, without inference.
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            decision_shadow_enabled=False,
            decision_shadow_deciders=[{"kind": "provider"}],
        )


def test_settings_example_inventory_contract():
    from io import StringIO

    from dotenv import dotenv_values

    example = Path(".env.example").read_text().replace("# CHAT_LLM_", "CHAT_LLM_")
    names = {name.lower() for name in dotenv_values(stream=StringIO(example))}
    assert names == set(Settings.model_fields)


async def test_ledger_create_upsert_clear_and_api_detail():
    from hermione.api.app import app

    stream = await streams.create_stream(kind=StreamKind.email, url="imap://fixture")
    report = {"version": 1, "status": "unknown", "code": "busy"}
    args = dict(
        stream_id=stream.id,
        external_id="fixture",
        disposition=Disposition.indexed,
        decided_by_rule="classifier:admitted",
        policy_version="v1",
    )
    scores = triage.TriageScores(0.1, 0.2, 0.3, 0.4)
    ledger_id = await write_ledger_entry(
        **args,
        scores=scores,
        message_ref={"subject": "fixture"},
        shadow_decision=report,
    )
    assert await write_ledger_entry(**args) == ledger_id
    rows = await get_ledger_entries(stream_id=stream.id)
    assert asdict(rows[0])["shadow_decision"] == report
    assert rows[0].scores == scores.to_dict()
    assert rows[0].message_ref == {"subject": "fixture"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(f"/api/quarantine/{ledger_id}")
    assert response.status_code == 200
    assert response.json()["shadow_decision"] == report
    assert response.json()["scores"] == scores.to_dict()
    replacement = {"version": 1, "status": "incomplete_evidence"}
    await write_ledger_entry(**args, shadow_decision=replacement)
    assert (await get_ledger_entries(stream_id=stream.id))[0].shadow_decision == replacement
    await write_ledger_entry(**args, shadow_decision=None)
    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id)
        assert ledger.shadow_decision is None
        assert ledger.scores == scores.to_dict()
        assert ledger.message_ref == {"subject": "fixture"}
        assert (
            await session.scalar(
                text("select shadow_decision is null from stream_triage_ledger where id=:id"),
                {"id": ledger_id},
            )
            is True
        )


async def test_full_email_poll_writes_report_without_open_transaction(monkeypatch, shadow):
    stream = await streams.create_stream(
        kind=StreamKind.email,
        url="imap://fixture",
        config={"mailboxes": ["INBOX"], "email_capture": {"strategy": "all"}},
    )
    msg = message()
    conn = SimpleNamespace(
        select=AsyncMock(),
        logout=AsyncMock(),
        uid=AsyncMock(return_value=SimpleNamespace(result="OK", lines=[b"", msg.as_bytes()])),
    )
    report = {"version": 1, "status": "unknown", "code": "busy"}

    async def evaluate(**kwargs):
        async with db_mod.engine.connect() as check:
            idle_transactions = await check.scalar(
                text(
                    "select count(*) from pg_stat_activity where datname=current_database() "
                    "and state='idle in transaction' and pid<>pg_backend_pid()"
                )
            )
        assert idle_transactions == 0
        return report

    monkeypatch.setattr(streams, "engine", db_mod.engine)
    monkeypatch.setattr(streams, "resolve_stream_secret", AsyncMock(return_value="fixture"))
    monkeypatch.setattr("hermione.ingest.streams.imap.connect_imap", AsyncMock(return_value=conn))
    monkeypatch.setattr(
        "hermione.ingest.streams.imap.poll_imap_mailbox", AsyncMock(return_value=([1], 10, 1))
    )
    monkeypatch.setattr(decisions, "evaluate_shadow", AsyncMock(side_effect=evaluate))
    await streams.poll_email_stream(stream)
    rows = await get_ledger_entries(stream_id=stream.id)
    assert len(rows) == 1
    assert rows[0].shadow_decision == report
    assert rows[0].scores == shadow.return_value.to_dict()
    assert rows[0].message_ref["subject"] == "Synthetic update"
    conn.logout.assert_awaited_once()


async def test_selective_dispatch_never_collects_shadow(monkeypatch, shadow):
    stream = await streams.create_stream(kind=StreamKind.email, url="imap://fixture")
    selective = AsyncMock()
    evaluate = AsyncMock()
    monkeypatch.setattr(streams, "_poll_selective_email_stream", selective)
    monkeypatch.setattr(decisions, "evaluate_shadow", evaluate)
    await streams._poll_email_stream(stream)
    selective.assert_awaited_once()
    evaluate.assert_not_called()
    shadow.assert_not_called()


@pytest.mark.parametrize("exit_kind", ["success", "error", "cancel"])
async def test_advisory_lock_excludes_concurrent_poll_and_releases(exit_kind, monkeypatch):
    monkeypatch.setattr(streams, "engine", db_mod.engine)
    stream_id = uuid.uuid4()

    async def run():
        async with streams.stream_poll_lock(stream_id) as first:
            assert first is True
            async with streams.stream_poll_lock(stream_id) as second:
                assert second is False
            if exit_kind == "error":
                raise RuntimeError("synthetic")
            if exit_kind == "cancel":
                raise asyncio.CancelledError

    if exit_kind == "success":
        await run()
    else:
        with pytest.raises(RuntimeError if exit_kind == "error" else asyncio.CancelledError):
            await run()
    async with streams.stream_poll_lock(stream_id) as reacquired:
        assert reacquired is True
