"""Scheduled evidence and continuations use synthetic sources and mocked inference."""

import json
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from lucid.chat import service as chat
from lucid.chat import turns
from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.streams.imap import receipt_metadata
from lucid.models.knowledge import (
    Document,
    DocumentStatus,
    ScheduledAIRun,
    Source,
    SourceObservation,
    Stream,
    StreamKind,
)
from lucid.schedules import evidence, execution, profiles
from lucid.schedules.schemas import account_ref
from lucid.understanding.evidence import fingerprint
from lucid.workers import chat as worker

START = datetime(2026, 3, 1, tzinfo=UTC)
END = START + timedelta(days=7)


def snap(stream, basis="received", accounts=()):
    profile = next(profiles._choices())[0]
    return dict(
        profile=profile,
        profile_id=profile["id"],
        timezone="UTC",
        prompt="Summarize and cite.",
        name="Synthetic brief",
        allow_hosted=False,
        scope={"stream_ids": [str(stream)], "account_ids": list(accounts), "time_basis": basis},
    )


async def newstream(kind):
    async with async_session() as s, s.begin():
        name = "fixture-" + str(uuid4())
        source = Source(name=name)
        stream = Stream(
            kind=kind,
            url=name,
            last_success_at=datetime.now(UTC),
            config={"account_ids": ["a", "b"]},
            cursor={"accounts": {"a": {"update_status": "HISTORICAL_UPDATE_COMPLETE"}}},
        )
        s.add_all([source, stream])
        await s.flush()
        return stream.id, source.id


async def doc(s, sid, source, title, meta=None, external=None):
    d = Document(
        stream_id=sid,
        source_id=source,
        title=title,
        normalized_content="Local " + title,
        source_meta=meta or {},
        content_type="text/plain",
        status=DocumentStatus.ready,
        external_id=external,
    )
    s.add(d)
    await s.flush()
    return d


async def test_prompt_driven_cross_source_reads_and_continuation(monkeypatch):
    from lucid.models.knowledge import ChatMessage
    from lucid.schedules import runner, service

    requests = []

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, data):
            encoded = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self):
            assert self.path == "/v1/models"
            self.send_json({"data": [{"id": "local-reads"}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/show":
                self.send_json(
                    {
                        "details": {"format": "gguf"},
                        "model_info": {
                            "general.architecture": "test",
                            "general.parameter_count": 1,
                        },
                    }
                )
                return
            assert self.path == "/v1/chat/completions"
            requests.append(body)
            msgs = body["messages"]
            start = max(i for i, x in enumerate(msgs) if x["role"] == "user")
            step = sum(x["role"] == "tool" for x in msgs[start:])
            follow = "other receipt" in msgs[start]["content"]
            plan = (
                [
                    ("search_records", {"kind": "email", "query": "shipping notice"}),
                    ("read_record", {"reference": 3}),
                ]
                if follow
                else [
                    ("list_sources", {}),
                    ("search_records", {"kind": "plaid", "currency": "USD", "query": "Marigold"}),
                    (
                        "correlate_records",
                        {"reference": 1, "relation": "merchant", "source": "source_1"},
                    ),
                    ("read_record", {"reference": 2}),
                ]
            )
            if step < len(plan):
                name, args = plan[step]
                msg = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": f"call_{step}",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                }
            else:
                msg = {
                    "role": "assistant",
                    "content": "Another receipt [3]."
                    if follow
                    else "The posting [1] matches this receipt [2].",
                }
            self.send_json(
                {
                    "choices": [
                        {
                            "message": msg,
                            "finish_reason": "tool_calls" if "tool_calls" in msg else "stop",
                        }
                    ],
                    "usage": {"total_tokens": 50},
                }
            )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(
        settings, "llm_ollama_base_url", f"http://127.0.0.1:{server.server_port}/v1"
    )
    monkeypatch.setattr(settings, "llm_ollama_model", "local-reads")
    try:
        mail, mail_src = await newstream(StreamKind.email)
        bank, bank_src = await newstream(StreamKind.plaid)
        outside, out_src = await newstream(StreamKind.email)
        when = datetime(2026, 3, 9, 8, tzinfo=UTC)
        valid = {
            "received_at": "2026-03-03T09:00:00+00:00",
            "received_at_source": "imap_internaldate",
        }
        async with async_session() as s, s.begin():
            receipt = await doc(s, mail, mail_src, "Marigold receipt", valid)
            extra = await doc(s, mail, mail_src, "Shipping notice", valid)
            await doc(s, outside, out_src, "ungranted-canary", valid)
            await doc(
                s,
                mail,
                mail_src,
                "outside-window-canary",
                {**valid, "received_at": START.isoformat()},
            )
            await doc(s, mail, mail_src, "unverified-date-canary", {})
            for acct, title in [("a", "Marigold"), ("b", "unselected-account-canary")]:
                key = acct + ":invoice"
                facts = {
                    "account_id": acct,
                    "date": "2026-03-03",
                    "status": "posted",
                    "merchant": title,
                    "account_holder_amount": "-24.30",
                    "currency": "USD",
                }
                h = fingerprint(facts)
                d = await doc(s, bank, bank_src, title, {"observation_fingerprint": h}, key)
                s.add(
                    SourceObservation(
                        document_id=d.id,
                        stream_id=bank,
                        record_type="transaction",
                        external_id=key,
                        fingerprint=h,
                        payload=facts,
                    )
                )
            profile = profiles.snapshot_profile(next(profiles._choices())[0]["id"])
            snapshot = {
                "profile": profile,
                "profile_id": profile["id"],
                "timezone": "UTC",
                "name": "Reconcile",
                "prompt": "Compare receipts to bank postings.",
                "allow_hosted": False,
                "window": "previous_week",
                "scope": {
                    "stream_ids": [str(mail), str(bank)],
                    "account_ids": [account_ref(bank, "a")],
                    "time_basis": "source",
                },
            }
            run = await service.new_run(s, snapshot, when, "test")
            ident = run.id
        await runner.execute(ident, 1, 101)
        async with async_session() as s:
            saved = await s.get(ScheduledAIRun, ident)
            assert (saved.status, saved.error_code) == ("succeeded", None)
            first = await s.get(ChatMessage, saved.assistant_message_id)
            assert len(first.citations) == 2 and len(first.tool_trace) == 4
            assert (
                saved.coverage["eligible_count"] == 5
                and saved.coverage["reviewed_count"] == 2
                and saved.coverage["partial"]
            )
            assert first.citations[1]["document_id"] == str(receipt.id)
            assert "Marigold" not in json.dumps(requests[0]["messages"])
            assert {t["function"]["name"] for t in requests[0]["tools"]} == {
                "list_sources",
                "inspect_record",
                "search_records",
                "read_record",
                "correlate_records",
            }
            first_rounds = len(requests)
            convo = saved.conversation_id
        submitted = await turns.create_turn(
            conversation_id=convo,
            content="Find the other receipt from the same window.",
            idempotency_key="tool-continue",
        )
        await worker.run_scheduled_followup(
            SimpleNamespace(job=SimpleNamespace(id=102)), str(submitted.turn.id)
        )
        async with async_session() as s:
            follow = await s.get(ChatMessage, submitted.turn.assistant_message_id)
            assert (follow.status, follow.error) == ("ready", None)
            assert [c["document_id"] for c in follow.citations] == [str(extra.id)] and len(
                follow.tool_trace
            ) == 2
        assert len(requests) == first_rounds + 3
        assert "canary" not in json.dumps(requests)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


async def test_read_cursors_grants_versions_and_derived_fields():
    from lucid.models.knowledge import DocumentEntity, Entity, Summary
    from lucid.schedules import read_tools

    sid, source = await newstream(StreamKind.email)
    snapshot = snap(sid)
    meta = {"received_at": START.isoformat(), "received_at_source": "imap_internaldate"}
    async with async_session() as db, db.begin():
        rows = []
        for i in range(70):
            row = await doc(db, sid, source, f"Snippet {i:02d}", meta)
            row.evidence_generation = str(i).zfill(64)
            rows.append(row)
        ordered = sorted(rows, key=lambda r: r.id)
        first = ordered[0]
        db.add(Summary(document_id=first.id, summary="Synthetic preserved note"))
        entity = Entity(name="Fixture shop", entity_type="organization")
        db.add(entity)
        await db.flush()
        for row in ordered[:2]:
            row.normalized_content += " Fixture shop"
            db.add(
                DocumentEntity(
                    document_id=row.id,
                    entity_id=entity.id,
                    context=json.dumps(
                        {
                            "generation": row.evidence_generation,
                            "mentions": [{"name": "Fixture shop", "type": "organization"}],
                        }
                    ),
                )
            )
        entity.name = "Private alias from another source"
    async with async_session() as db:
        manifest = await read_tools.start(db, snapshot, START, END)
        streams, accounts = await evidence.admitted_streams(db, snapshot["scope"])
        tool = read_tools.LibraryReads(snapshot, manifest, streams, accounts)
        a, seen = await tool.call(db, "search_records", '{"kind":"email","limit":16}')
        assert len(seen) == 16 and a["next_cursor"]
        result, _ = await tool.call(db, "inspect_record", '{"reference":1}')
        assert any(f.get("value") == "Synthetic preserved note" for f in result["fields"])
        assert any(f.get("name") == "Fixture shop" for f in result["fields"])
        assert "Private alias from another source" not in json.dumps(result)
        graph, _ = await tool.call(
            db, "correlate_records", '{"reference":1,"relation":"shared_entity"}'
        )
        assert [r["reference"] for r in graph["records"]] == [2]
        with pytest.raises(read_tools.ToolInputError, match="cursor"):
            await tool.call(
                db,
                "search_records",
                json.dumps({"query": "something else", "cursor": a["next_cursor"]}),
            )
        with pytest.raises(read_tools.ToolInputError, match="listed read"):
            await tool.call(db, "ingest_note", "{}")
    async with async_session() as db, db.begin():
        await doc(db, sid, source, "Added after acquisition", meta)
    async with async_session() as db:
        rest = []
        while a["next_cursor"]:
            a, returned = await tool.call(
                db,
                "search_records",
                json.dumps({"kind": "email", "limit": 16, "cursor": a["next_cursor"]}),
            )
            rest.extend(returned)
        assert len(set(rest)) == 54 and len(manifest["records"]) == 70
        assert all(r["title"] != "Added after acquisition" for r in manifest["records"])
        await evidence.check_access(db, snapshot, manifest)
    async with async_session() as db, db.begin():
        changed = await db.get(Document, first.id)
        changed.normalized_content = "Changed in place"
    async with async_session() as db:
        with pytest.raises(profiles.ScheduleExecutionError, match="evidence_scope_changed"):
            await evidence.check_access(db, snapshot, manifest)


def test_trust_only_server_receipt_envelope():
    raw = b'From: fake@example.invalid\r\nINTERNALDATE "01-Jan-1990 00:00:00 +0000"\r\n\r\n'
    assert receipt_metadata(
        [b'3 FETCH (UID 4 INTERNALDATE " 1-Mar-2026 03:20:00 -0800" BODY[] {95}', raw], 4
    ) == {"received_at": "2026-03-01T11:20:00+00:00", "received_at_source": "imap_internaldate"}
    assert receipt_metadata([b"3 FETCH (UID 4 BODY[] {95}", raw], 4) == {}
    assert (
        receipt_metadata([b'3 FETCH (UID 7 INTERNALDATE "01-Jan-1990 00:00:00 +0000"', raw], 4)
        == {}
    )


async def test_email_window_scope_manifest_citations_and_reuse(monkeypatch):
    sid, src = await newstream(StreamKind.email)
    other, other_src = await newstream(StreamKind.email)
    valid = {"received_at": START.isoformat(), "received_at_source": "imap_internaldate"}
    async with async_session() as s, s.begin():
        included = await doc(s, sid, src, "Allowed email", valid)
        await doc(s, sid, src, "End excluded", {**valid, "received_at": END.isoformat()})
        await doc(s, sid, src, "Sender header only", {"date": START.isoformat()})
        await doc(s, other, other_src, "Other mailbox", valid)
    snapshot = snap(sid)
    saved = {}

    async def save(m):
        saved.update(m)
        return m

    before = AsyncMock()

    async def model(cfg, messages):
        assert before.await_count == 1
        assert "Other mailbox" not in str(messages) and "Sender header only" not in str(messages)
        return "Local evidence [1]."

    monkeypatch.setattr(execution, "model_answer", model)
    monkeypatch.setattr(execution, "require_available", AsyncMock())
    result, citations, coverage = await execution.execute_scheduled(
        snapshot=snapshot,
        window_start=START,
        window_end=END,
        manifest=None,
        persist_manifest=save,
        mark_dispatched=before,
    )
    assert (
        "Partial coverage" in result
        and coverage["eligible_count"] == coverage["reviewed_count"] == 1
    )
    assert coverage["unknown_received_time"] == 1 and citations[0]["document_id"] == str(
        included.id
    )
    async with async_session() as s, s.begin():
        (await s.get(Document, included.id)).normalized_content = "changed since first run"
    captured = saved["records"][0]["excerpt"]
    monkeypatch.setattr(execution, "model_answer", AsyncMock(return_value="Again [1]."))
    await execution.execute_scheduled(
        snapshot=snapshot,
        window_start=START,
        window_end=END,
        manifest=saved,
        persist_manifest=AsyncMock(side_effect=AssertionError),
        mark_dispatched=before,
    )
    assert captured in str(
        execution.model_answer.await_args
    ) and "changed since first run" not in str(execution.model_answer.await_args)
    async with async_session() as s, s.begin():
        (await s.get(Document, included.id)).archived_at = END
    with pytest.raises(profiles.ScheduleExecutionError, match="evidence_scope_changed"):
        await execution.answer(snapshot, saved, [], before)
    assert execution.model_answer.await_count == 1


async def test_postings_current_selected_duplicate_candidates_and_hosted_rejection(monkeypatch):
    sid, src = await newstream(StreamKind.plaid)
    async with async_session() as s, s.begin():

        async def posting(key, day, acct="a", status="posted", currency="USD", amount="-12.0"):
            facts = dict(
                account_id=acct,
                transaction_id=key,
                status=status,
                date=day,
                merchant="Synthetic store",
                description="Fixture",
                account_holder_amount=amount,
                currency=currency,
            )
            f = fingerprint(facts)
            d = await doc(s, sid, src, key, {"observation_fingerprint": f}, acct + ":" + key)
            o = SourceObservation(
                stream_id=sid,
                document_id=d.id,
                external_id=acct + ":" + key,
                record_type="transaction",
                fingerprint=f,
                payload=facts,
            )
            s.add(o)
            await s.flush()
            return d

        first = await posting("One", "2026-03-02")
        second = await posting("Two", "2026-03-04", amount="-12.00")
        await posting("Other account", "2026-03-02", "b")
        await posting("Pending", "2026-03-02", status="pending")
        await posting("Other currency", "2026-03-02", currency="CAD")
        removed = await posting("Removed", "2026-03-02")
        s.add(
            SourceObservation(
                stream_id=sid,
                document_id=removed.id,
                external_id=removed.external_id,
                record_type="transaction",
                payload={"status": "removed"},
                fingerprint="removed",
            )
        )
    snapshot = snap(sid, "posted", [account_ref(sid, "a")])
    m = await evidence.capture(snapshot, START, END)
    assert m["coverage"]["eligible_count"] == 3 and m["coverage"]["reviewed_count"] == 3
    assert m["pairs"] == [[str(first.id), str(second.id)]] and m["local_only"]
    monkeypatch.setattr(settings, "chat_llm_base_url", "https://provider.example.invalid/v1")
    snapshot["profile"] = next(profiles._choices())[0]
    snapshot["allow_hosted"] = True
    probe = AsyncMock(side_effect=AssertionError("No hosted probe or inference"))
    monkeypatch.setattr(execution, "require_available", probe)
    with pytest.raises(profiles.ScheduleExecutionError, match="local_model_required"):
        await execution.answer(snapshot, m, [], AsyncMock())
    assert not probe.called


async def test_empty_followup_binding_and_denied_legacy_escape(monkeypatch):
    sid, src = await newstream(StreamKind.email)
    snapshot = snap(sid)
    manifest = await evidence.capture(snapshot, START, END)
    model = AsyncMock(side_effect=AssertionError("No inference for empty input"))
    monkeypatch.setattr(execution, "model_answer", model)
    async with async_session() as s, s.begin():
        turn = await turns.create_scheduled_turn(
            s,
            content=snapshot["prompt"],
            idempotency_key="scheduled-run/" + str(uuid4()),
            title="Empty brief",
        )
        turn.status = "succeeded"
        run = ScheduledAIRun(
            trigger="test",
            status="succeeded",
            snapshot=snapshot,
            manifest=manifest,
            scheduled_for=END,
            window_start=START,
            window_end=END,
            coverage=manifest["coverage"],
            conversation_id=turn.conversation_id,
            turn_id=turn.id,
            assistant_message_id=turn.assistant_message_id,
        )
        s.add(run)
        await s.flush()
    assert run.conversation_id not in {v.id for v in await chat.list_recent_conversations()}
    assert await chat.get_conversation(run.conversation_id)
    assert run.conversation_id in {v.id for v in await chat.list_recent_conversations()}
    with pytest.raises(profiles.ScheduleExecutionError, match="use_scheduled_conversation_turns"):
        await chat.send_message(run.conversation_id, "expand")
    follow = await turns.create_turn(
        conversation_id=run.conversation_id, content="More detail?", idempotency_key=str(uuid4())
    )
    assert follow.turn.id not in await turns.list_unenqueued_turn_ids()
    assert follow.turn.id in await turns.list_unenqueued_turn_ids(scheduled=True)
    assert not await turns.claim_turn(follow.turn.id)
    import procrastinate

    dedicated = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=settings.database_url.replace("postgresql+psycopg://", "postgresql://")
        )
    )
    async with dedicated.open_async():
        # Simulate death after inserting the queue delivery but before recording its ID.
        queue_id = await dedicated.configure_task(
            "run_scheduled_followup",
            queue="scheduled-ai-execution",
            queueing_lock=f"chat-turn:{follow.turn.id}",
        ).defer_async(turn_id=str(follow.turn.id))
        await worker.reconcile_scheduled_followups(queue_app=dedicated)
        assert (await turns.get_turn(follow.turn.id)).procrastinate_job_id == queue_id
    await worker.run_scheduled_followup(
        SimpleNamespace(job=SimpleNamespace(id=queue_id)), str(follow.turn.id)
    )
    reply = await turns.get_turn_submission(follow.turn.id)
    assert (
        reply.turn.status == "succeeded"
        and "No eligible records" in reply.assistant_message.content
    )
    assert not model.called
    async with async_session() as s, s.begin():
        (await s.get(Stream, sid)).kind = StreamKind.rss
    with pytest.raises(profiles.ScheduleExecutionError):
        await chat.get_conversation(run.conversation_id)
    assert run.conversation_id not in {v.id for v in await chat.list_recent_conversations()}


async def test_permitted_models_and_untrusted_citation(monkeypatch):
    monkeypatch.setattr(settings, "scheduled_ai_models", ["extra-fixture"])
    monkeypatch.setattr(
        profiles, "advertised_models", AsyncMock(return_value={"extra-fixture:latest"})
    )
    catalog = await profiles.list_profiles()
    assert all(r["model"] != "extra-fixture" for r in catalog)
    # The operator's old explicit model remains resolvable for pinned jobs.
    from dataclasses import replace

    from lucid import model_routing

    legacy = model_routing.pinned(
        replace(settings.chat_llm_provider_config, model="extra-fixture")
    )
    assert profiles.resolve_profile(legacy, local_only=True).model == "extra-fixture"
    assert any(not r["available"] for r in catalog)
    assert all("api_key" not in r and "base_url" not in r for r in catalog)
    with pytest.raises(profiles.ScheduleExecutionError):
        profiles.snapshot_profile("https://unapproved.example.invalid")
    with pytest.raises(profiles.ScheduleExecutionError, match="invalid_model_citation"):
        execution.cite_answer("Answer [77]", [{"id": "fixture"}])


def test_cross_turn_evidence_budget_includes_retained_trace():
    from lucid.schedules.tool_execution import check_manifest_size

    check_manifest_size({"records": [], "current_tool_trace": []})
    with pytest.raises(profiles.ScheduleExecutionError, match="evidence_budget_exceeded"):
        check_manifest_size({"current_tool_trace": ["é" * 525_000]})


async def test_followup_uses_prior_displayed_source_order(monkeypatch):
    from lucid.chat.agent import ChatAgentMessage

    # Deliberately use reverse lexical order: the drawer numbers by citation appearance.
    records = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    run = SimpleNamespace(status="succeeded", snapshot={}, manifest={"records": records})
    previous = chat._agent_message(
        SimpleNamespace(
            role="assistant",
            content="Decision [1], deadline [2].",
            citations=[{"document_id": "c"}, {"document_id": "a"}],
            tool_trace=[{"tool_name": "search_records", "returned_document_ids": ["b"]}],
        )
    )
    question = ChatAgentMessage(role="user", content="Which deadline did source [2] give?")
    model = AsyncMock()
    monkeypatch.setattr(execution, "answer", model)
    await execution.answer_followup(run, [previous, question], AsyncMock())
    history = model.await_args.args[2]
    assert "displayed [1] = evidence [3], displayed [2] = evidence [1]" in history[0]["content"]
    assert "displayed [3]" not in history[0]["content"]
    assert previous.source_document_ids == ("c", "a", "b")
    assert history[1]["content"] == question.content
    previous = ChatAgentMessage(
        role="assistant", content="Old", source_document_ids=("outside-original-manifest",)
    )
    with pytest.raises(profiles.ScheduleExecutionError, match="evidence_scope_changed"):
        await execution.answer_followup(run, [previous, question], AsyncMock())
    assert model.await_count == 1
