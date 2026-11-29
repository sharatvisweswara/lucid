"""Scope and provenance regressions for scheduled read tools."""

import json
from uuid import uuid4

import pytest
from sqlalchemy import text

from lucid.db import async_session
from lucid.models.knowledge import (
    CorrectionDecision,
    SourceObservation,
    StreamKind,
    UnderstandingRevision,
)
from lucid.schedules import evidence, profiles, read_tools
from lucid.schedules.schemas import account_ref
from lucid.understanding.evidence import fingerprint
from tests.test_schedule_execution import END, START, doc, newstream, snap


async def test_monthly_amount_correlations_require_amount_boundaries_currency_and_signed_posting():
    mail, mail_source = await newstream(StreamKind.email)
    bank, bank_source = await newstream(StreamKind.plaid)
    snapshot = snap(mail, "source", [account_ref(bank, "a")])
    snapshot["scope"]["stream_ids"].append(str(bank))
    async with async_session() as db, db.begin():
        for title in (
            "Receipt USD 12.30.",
            "USD 112.30",
            "EUR 12.30",
            "reference 12",
            "USD +12.30",
            "USD 12.301",
            "USD 012.30",
            "order USD 12,300",
            "$12.30",
        ):
            await doc(
                db,
                mail,
                mail_source,
                title,
                {"received_at_source": "imap_internaldate", "received_at": START.isoformat()},
            )
        for n, (value, currency) in enumerate(
            [("-12.30", "USD"), ("-12.300", "USD"), ("+12.30", "USD"), ("-12.30", "EUR")]
        ):
            key = f"a:{n}"
            facts = {
                "date": "2026-03-02",
                "status": "posted",
                "account_holder_amount": value,
                "currency": currency,
                "account_id": "a",
                "description": f"Posting {n}",
            }
            digest = fingerprint(facts)
            d = await doc(
                db, bank, bank_source, f"Posting {n}", {"observation_fingerprint": digest}, key
            )
            db.add(
                SourceObservation(
                    record_type="transaction",
                    stream_id=bank,
                    document_id=d.id,
                    external_id=key,
                    fingerprint=digest,
                    payload=facts,
                )
            )
    async with async_session() as db:
        manifest = await read_tools.start(db, snapshot, START, END)
        sources, accounts = await evidence.admitted_streams(db, snapshot["scope"])
        library = read_tools.LibraryReads(snapshot, manifest, sources, accounts)
        result, _ = await library.call(
            db, "search_records", '{"kind":"plaid","query":"Posting 0"}'
        )
        assert len(result["records"]) == 1
        result, _ = await library.call(
            db, "correlate_records", '{"reference":1,"relation":"amount"}'
        )
        assert {x["title"] for x in result["records"]} == {"Receipt USD 12.30.", "Posting 1"}
        assert all("basis" in x for x in result["records"])


async def test_post_snapshot_correction_decision_cannot_enter_first_inspection():
    sid, source = await newstream(StreamKind.email)
    snapshot = snap(sid)
    async with async_session() as db, db.begin():
        d = await doc(
            db,
            sid,
            source,
            "A granted document",
            {"received_at": START.isoformat(), "received_at_source": "imap_internaldate"},
        )
        d.evidence_generation = "a" * 64
        rev = UnderstandingRevision(
            id=uuid4(),
            document_id=d.id,
            evidence_generation=d.evidence_generation,
            payload_hash="b" * 64,
            report={},
            contracts={},
            lineage={},
        )
        db.add(rev)
    async with async_session() as db:
        manifest = await read_tools.start(db, snapshot, START, END)
    async with async_session() as db, db.begin():
        db.add(
            CorrectionDecision(
                id=uuid4(),
                document_id=d.id,
                revision_id=rev.id,
                version=1,
                idempotency_key=uuid4(),
                payload_hash="c" * 64,
            )
        )
    async with async_session() as db:
        await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        streams, accounts = await evidence.admitted_streams(db, snapshot["scope"])
        library = read_tools.LibraryReads(snapshot, manifest, streams, accounts)
        result, _ = await library.call(db, "search_records", "{}")
        args = json.dumps({"reference": result["records"][0]["reference"]})
        with pytest.raises(profiles.ScheduleExecutionError, match="evidence_scope_changed"):
            await library.call(db, "inspect_record", args)
