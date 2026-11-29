"""A schedule discovers sources once per occurrence; historic runs retain their roster."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from lucid.db import async_session
from lucid.ingest.streams.plaid import PAUSE_REASONS
from lucid.models.knowledge import (
    AISchedule,
    ScheduledAIRun,
    Source,
    Stream,
    StreamKind,
    UnderstandingRun,
)
from lucid.schedules import evidence, profiles, read_tools, runner, service
from lucid.schedules.schemas import Definition, account_ref
from lucid.understanding.evidence import fingerprint
from tests.test_schedule_execution import doc, newstream


async def test_saved_legacy_schedule_resolves_current_sources_and_freezes_each_occurrence(
    monkeypatch,
):
    mail, _ = await newstream(StreamKind.email)
    bank, _ = await newstream(StreamKind.plaid)
    original = {"stream_ids": [str(mail)], "time_basis": "received", "account_ids": []}
    profile, _ = next(profiles._choices())
    monkeypatch.setattr(profiles, "advertised_models", AsyncMock(return_value={profile["model"]}))
    body = Definition(
        name="Example",
        prompt="Summarize the past day",
        cron="0 7 * * *",
        timezone="UTC",
        profile_id=profile["id"],
        window="previous_day",
    )
    saved = await service.save(body)
    assert "scope" not in saved
    async with async_session() as db, db.begin():
        schedule = await db.get(AISchedule, saved["id"])
        schedule.definition = {**schedule.definition, "scope": original}
        (await db.get(Stream, mail)).enabled = False
    first = await service.manual("first", schedule_id=saved["id"])
    await runner.cancel_run(first["id"])
    extra, _ = await newstream(StreamKind.slack)
    async with async_session() as db, db.begin():
        (await db.get(Stream, bank)).config = {"account_ids": ["b"]}
    second = await service.manual("second", schedule_id=saved["id"])
    async with async_session() as db:
        earlier = (await db.get(ScheduledAIRun, first["id"])).snapshot["scope"]
        later = (await db.get(ScheduledAIRun, second["id"])).snapshot["scope"]
        assert set(earlier["stream_ids"]) == {str(mail), str(bank)}
        assert set(earlier["account_ids"]) == {account_ref(bank, k) for k in ("a", "b")}
        assert set(later["stream_ids"]) == {str(mail), str(bank), str(extra)}
        assert later["time_basis"] == "source" and later["account_ids"] == [account_ref(bank, "b")]
        with pytest.raises(profiles.ScheduleExecutionError, match="account_scope_changed"):
            await evidence.admitted_streams(db, earlier)
        assert (await db.get(AISchedule, saved["id"])).definition["scope"] == original
    async with async_session() as db, db.begin():
        s = await db.get(Stream, bank)
        s.enabled = False
        s.last_error = PAUSE_REASONS["item_removed"]
        await db.flush()
        assert str(bank) not in (await evidence.automatic_scope(db, hosted=False))["stream_ids"]
        with pytest.raises(profiles.ScheduleExecutionError, match="account_scope_changed"):
            await evidence.admitted_streams(db, later)


async def test_manual_library_has_explicit_provenance_and_remains_local():
    async with async_session() as db, db.begin():
        names = {n: Source(name=n) for n in ("file", "note", "url", "email", "plaid")}
        db.add_all(names.values())
        await db.flush()
        for name in ("file", "note", "url"):
            await doc(db, None, names[name].id, "imported " + name)
        parent = await doc(db, None, names["email"].id, "manual message", {"eml_import": True})
        await doc(
            db,
            None,
            names["email"].id,
            "manually imported attachment",
            {"email_attachment": True, "parent_email_document_id": str(parent.id)},
        )
        await doc(
            db,
            None,
            names["email"].id,
            "detached attachment canary",
            {"email_attachment": True, "parent_email_document_id": "missing"},
        )
        await doc(db, None, names["email"].id, "detached inbox canary")
        await doc(db, None, names["plaid"].id, "unlinked bank canary")
        await doc(db, None, names["url"].id, "detached feed canary", external="former-feed-id")
    now = datetime.now(UTC)
    for hosted in (False, True):
        async with async_session() as db:
            scope = await evidence.automatic_scope(db, hosted=hosted)
            snapshot = {"scope": scope, "timezone": "UTC"}
            state = await read_tools.start(
                db, snapshot, now - timedelta(hours=1), now + timedelta(hours=1)
            )
            sources, accounts = await evidence.admitted_streams(db, scope)
            tools = read_tools.LibraryReads(snapshot, state, sources, accounts)
            out, _ = await tools.call(db, "list_sources", "{}")
            assert bool(out["sources"]) is not hosted
            out, _ = await tools.call(
                db, "search_records", "{}" if hosted else '{"source":"library"}'
            )
            assert len(out["records"]) == (0 if hosted else 5)
            assert "canary" not in json.dumps(out)
            assert await evidence.check_access(db, snapshot, state) is (not hosted)


async def test_hosted_discovery_never_returns_private_metadata_counts_or_uncleared_rows(
    monkeypatch,
):
    mail, sid = await newstream(StreamKind.email)
    bank, _ = await newstream(StreamKind.plaid)
    now = datetime.now(UTC)
    meta = {"received_at_source": "imap_internaldate", "received_at": now.isoformat()}
    async with async_session() as db, db.begin():
        (await db.get(Stream, mail)).title = "private-mailbox-canary"
        (await db.get(Stream, bank)).title = "private-bank-canary"
        clear = await doc(db, mail, sid, "public release announcement", meta)
        clear.evidence_generation = fingerprint("current")
        db.add(
            UnderstandingRun(
                document_id=clear.id,
                evidence_generation=clear.evidence_generation,
                policy_generation=fingerprint("policy"),
                status="succeeded",
                report={
                    "classification": {
                        "labels": {
                            "finance": {
                                "decision": "absent",
                                "coverage_complete": True,
                                "probability": 0.01,
                            }
                        }
                    }
                },
            )
        )
        await doc(db, mail, sid, "finance-canary", {**meta, "processing_policy": "local_only"})
        await doc(db, mail, sid, "uncleared-canary", meta)
    async with async_session() as db:
        scope = await evidence.automatic_scope(db, hosted=True)
        assert scope["stream_ids"] == [str(mail)] and not scope["account_ids"]
        snapshot = {"scope": scope, "timezone": "UTC"}
        state = await read_tools.start(
            db, snapshot, now - timedelta(hours=1), now + timedelta(hours=1)
        )
        streams, accounts = await evidence.admitted_streams(db, scope)
        lib = read_tools.LibraryReads(snapshot, state, streams, accounts)
        result, _ = await lib.call(db, "list_sources", "{}")
        assert result["sources"] == [
            {"source": "source_1", "kind": "email", "time_basis": "received"}
        ]
        result, ids = await lib.call(db, "search_records", '{"limit":1}')
        assert ids == [1] and result["records"][0]["title"] == "public release announcement"
        assert result["next_cursor"] is None
        assert "canary" not in json.dumps(result)
        assert await evidence.check_access(db, snapshot, state) is False
        assert state["coverage"]["hosted_nonfinancial_only"]

    # Inspect each would-be hosted request, even with the last-resort text screen stubbed open.
    from lucid.config import settings
    from lucid.model_routing import pinned
    from lucid.schedules import execution, tool_execution

    monkeypatch.setattr(settings, "llm_openai_model", "example")
    monkeypatch.setattr(settings, "llm_openai_api_key", "synthetic")
    snapshot.update(
        profile=pinned(settings.provider_config("openai")),
        allow_hosted=True,
        prompt="Find the project announcement.",
        read_protocol=2,
    )
    calls = []

    async def answer(cfg, messages, **kwargs):
        assert cfg.name == "openai" and "canary" not in json.dumps(messages)
        calls.append(json.loads(json.dumps(messages)))
        if len(calls) <= 2:
            return {
                "tool_calls": [
                    {
                        "id": "t" + str(len(calls)),
                        "function": {
                            "name": ("list_sources" if len(calls) == 1 else "search_records"),
                            "arguments": "{}",
                        },
                    }
                ]
            }, 5
        return {"content": "The announcement is here [1]."}, 5

    monkeypatch.setattr(tool_execution, "model_answer", answer)
    monkeypatch.setattr(tool_execution, "local_screen", AsyncMock(return_value=True))
    monkeypatch.setattr(tool_execution, "require_available", AsyncMock())

    async def save(manifest):
        return manifest

    text, citations, counts = await execution.execute_scheduled(
        snapshot=snapshot,
        window_start=now - timedelta(hours=1),
        window_end=now + timedelta(hours=1),
        manifest=None,
        persist_manifest=save,
        mark_dispatched=AsyncMock(),
    )
    assert len(calls) == 3 and "nonfinancial" in text
    assert counts["hosted_nonfinancial_only"] and len(citations) == 1
    assert "public release announcement" in str(calls[-1])
