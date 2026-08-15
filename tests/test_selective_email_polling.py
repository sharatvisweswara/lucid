"""Phase 3 selective-email ledger and polling integration tests."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select, update

from hermione.db import async_session
from hermione.ingest.streams.imap import ImapMessageMetadata, ImapMetadataPoll
from hermione.models.knowledge import (
    Document,
    EmailMessageLocation,
    Source,
    StreamKind,
    StreamTriageLedger,
    TriageDisposition,
)
from hermione.streams.service import create_stream


@pytest.mark.asyncio
async def test_metadata_upsert_creates_privacy_safe_skipped_ledger_and_location():
    """An unflagged discovery stores only a recheckable ledger location."""
    from hermione.triage.service import upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://metadata.example.com")
    record = ImapMessageMetadata(
        mailbox="INBOX",
        uidvalidity=91,
        uid=42,
        message_id="<unflagged@example.com>",
        flags=("\\Seen",),
    )

    ledger_id = await upsert_email_metadata(stream.id, record)

    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id)
        location = (
            await session.execute(
                select(EmailMessageLocation).where(EmailMessageLocation.ledger_id == ledger_id)
            )
        ).scalar_one()

    assert ledger is not None
    assert ledger.disposition == TriageDisposition.skipped
    assert ledger.document_id is None
    assert ledger.message_ref is None
    assert ledger.signal_snapshot == {"matched": False, "flag": "\\Flagged"}
    assert location.mailbox == "INBOX"
    assert location.flags == ["\\Seen"]
    assert location.present is True


@pytest.mark.asyncio
async def test_metadata_upsert_is_atomic_under_concurrent_observation():
    """Concurrent force-poll reconciliation creates one ledger and one location."""
    from hermione.triage.service import upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://atomic.example.com")
    record = ImapMessageMetadata(
        "INBOX", 91, 43, "<atomic@example.com>", ("\\Seen",)
    )

    ledger_ids = await asyncio.gather(
        upsert_email_metadata(stream.id, record),
        upsert_email_metadata(stream.id, record),
    )

    assert ledger_ids[0] == ledger_ids[1]
    async with async_session() as session:
        locations = list(
            (
                await session.execute(
                    select(EmailMessageLocation).where(
                        EmailMessageLocation.ledger_id == ledger_ids[0]
                    )
                )
            ).scalars()
        )
    assert len(locations) == 1


@pytest.mark.asyncio
async def test_metadata_upsert_deduplicates_message_id_locations_and_reopens_on_flag():
    """A flag at any present location changes one ledger row to pending exactly once."""
    from hermione.triage.service import upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://locations.example.com")
    message_id = "<multi-location@example.com>"

    first_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 4, 10, message_id, ("\\Seen",)),
    )
    second_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("Archive", 4, 11, message_id, ("\\Flagged",)),
    )

    assert second_id == first_id
    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, first_id)
        locations = list(
            (
                await session.execute(
                    select(EmailMessageLocation).where(EmailMessageLocation.ledger_id == first_id)
                )
            ).scalars()
        )

    assert ledger is not None
    assert ledger.disposition == TriageDisposition.pending
    assert ledger.document_id is None
    assert ledger.signal_matched_at is not None
    assert len(locations) == 2


@pytest.mark.asyncio
async def test_pending_signal_decision_is_monotonic_after_flag_removal():
    """Once observed, capture intent survives a later unflagged metadata refresh."""
    from hermione.triage.service import upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://monotonic.example.com")
    flagged = ImapMessageMetadata(
        "INBOX", 4, 12, "<monotonic@example.com>", ("\\Flagged",)
    )
    ledger_id = await upsert_email_metadata(stream.id, flagged)

    async with async_session() as session:
        first = await session.get(StreamTriageLedger, ledger_id)
        assert first is not None
        matched_at = first.signal_matched_at

    await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 4, 12, "<monotonic@example.com>", ("\\Seen",)),
    )

    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id)
    assert ledger is not None
    assert ledger.disposition == TriageDisposition.pending
    assert ledger.signal_snapshot == {"matched": True, "flag": "\\Flagged"}
    assert ledger.signal_matched_at == matched_at


@pytest.mark.asyncio
async def test_metadata_upsert_preserves_historical_terminal_decisions():
    """Selective discovery must not reinterpret legacy all-mail ledger rows."""
    from hermione.triage.service import upsert_email_metadata, write_ledger_entry

    stream = await create_stream(kind=StreamKind.email, url="imap://terminal.example.com")
    ledger_id = await write_ledger_entry(
        stream.id,
        "<terminal@example.com>",
        TriageDisposition.rejected,
        "legacy-triage",
        "legacy",
    )

    returned_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 4, 13, "<terminal@example.com>", ("\\Flagged",)),
    )

    assert returned_id == ledger_id
    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id)
        locations = list(
            (
                await session.execute(
                    select(EmailMessageLocation).where(
                        EmailMessageLocation.ledger_id == ledger_id
                    )
                )
            ).scalars()
        )
    assert ledger is not None
    assert ledger.disposition == TriageDisposition.rejected
    assert ledger.signal_snapshot is None
    assert locations == []


@pytest.mark.asyncio
async def test_claim_pending_email_captures_due_rows_in_oldest_retry_order():
    """Retries claim only due pending work and leave not-yet-due rows untouched."""
    from datetime import UTC, datetime, timedelta

    from hermione.triage.service import claim_pending_email_captures, upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://pending.example.com")
    due_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 3, 1, "<due@example.com>", ("\\Flagged",)),
    )
    future_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 3, 2, "<future@example.com>", ("\\Flagged",)),
    )
    async with async_session() as session:
        future = await session.get(StreamTriageLedger, future_id)
        assert future is not None
        future.next_capture_retry_at = datetime.now(UTC) + timedelta(hours=1)
        await session.commit()

    claims = await claim_pending_email_captures(stream.id, limit=5)

    assert [claim.ledger_id for claim in claims] == [due_id]
    assert claims[0].mailbox == "INBOX"
    async with async_session() as session:
        due = await session.get(StreamTriageLedger, due_id)
        future = await session.get(StreamTriageLedger, future_id)
    assert due is not None and due.capture_attempts == 1
    assert future is not None and future.capture_attempts == 0


@pytest.mark.asyncio
async def test_pending_rows_without_locations_do_not_starve_claimable_work():
    """The SQL limit applies only after excluding rows that cannot be fetched."""
    from hermione.triage.service import claim_pending_email_captures, upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://claimable.example.com")
    async with async_session() as session:
        session.add(
            StreamTriageLedger(
                stream_id=stream.id,
                external_id="<missing-location@example.com>",
                disposition=TriageDisposition.pending,
                decided_by_rule="imap-flagged",
                policy_version="1",
                signal_matched_at=datetime.now(UTC) - timedelta(days=1),
                next_capture_retry_at=datetime.now(UTC) - timedelta(hours=1),
            )
        )
        await session.commit()
    claimable_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 3, 3, "<claimable@example.com>", ("\\Flagged",)),
    )

    claims = await claim_pending_email_captures(stream.id, limit=1)

    assert [claim.ledger_id for claim in claims] == [claimable_id]


@pytest.mark.asyncio
async def test_concurrent_pending_claimers_receive_one_capture_attempt():
    """Row locking and the lease prevent duplicate body work across force polls."""
    from hermione.triage.service import claim_pending_email_captures, upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://claim-race.example.com")
    ledger_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 3, 4, "<claim-race@example.com>", ("\\Flagged",)),
    )

    batches = await asyncio.gather(
        claim_pending_email_captures(stream.id, limit=1),
        claim_pending_email_captures(stream.id, limit=1),
    )

    claims = [claim for batch in batches for claim in batch]
    assert [claim.ledger_id for claim in claims] == [ledger_id]


@pytest.mark.asyncio
async def test_recheck_budget_selects_oldest_location_first():
    """A bounded scan eventually gives the stalest skipped location a turn."""
    from hermione.triage.service import select_skipped_email_locations, upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://fairness.example.com")
    first_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 3, 5, "<newer@example.com>", ("\\Seen",)),
    )
    second_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 3, 6, "<older@example.com>", ("\\Seen",)),
    )
    async with async_session() as session:
        await session.execute(
            update(EmailMessageLocation)
            .where(EmailMessageLocation.ledger_id == first_id)
            .values(last_checked_at=datetime.now(UTC))
        )
        await session.execute(
            update(EmailMessageLocation)
            .where(EmailMessageLocation.ledger_id == second_id)
            .values(last_checked_at=datetime.now(UTC) - timedelta(days=1))
        )
        await session.commit()

    selected = await select_skipped_email_locations(stream.id, limit=1)

    assert [location.ledger_id for location in selected] == [second_id]


@pytest.mark.asyncio
async def test_completion_rejects_a_non_pending_ledger_transition():
    """A stale capture result cannot overwrite a terminal or skipped decision."""
    from hermione.triage.service import complete_pending_email_capture, upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://completion.example.com")
    ledger_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 5, 1, "<still-skipped@example.com>", ("\\Seen",)),
    )

    with pytest.raises(RuntimeError, match="not pending"):
        await complete_pending_email_capture(ledger_id, uuid.uuid4())

    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id)
    assert ledger is not None
    assert ledger.disposition == TriageDisposition.skipped
    assert ledger.document_id is None


@pytest.mark.asyncio
async def test_capture_failure_uses_sanitized_backoff_capped_at_24_hours():
    """Per-item retries persist no credential and never exceed the planned cap."""
    from hermione.triage.service import fail_pending_email_capture, upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://backoff.example.com")
    ledger_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 5, 2, "<backoff@example.com>", ("\\Flagged",)),
    )
    async with async_session() as session:
        await session.execute(
            update(StreamTriageLedger)
            .where(StreamTriageLedger.id == ledger_id)
            .values(capture_attempts=30)
        )
        await session.commit()
    before = datetime.now(UTC)

    await fail_pending_email_capture(ledger_id, "LOGIN ada@example.com super-secret-token")

    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id)
    assert ledger is not None
    assert "super-secret-token" not in (ledger.capture_last_error or "")
    assert ledger.next_capture_retry_at is not None
    assert before < ledger.next_capture_retry_at <= before + timedelta(hours=24, seconds=1)


@pytest.mark.asyncio
async def test_uidvalidity_reset_retires_old_locations_before_reconciliation():
    """Old UID namespaces stop participating in rechecks after a mailbox reset."""
    from hermione.triage.service import (
        mark_stale_email_locations,
        select_skipped_email_locations,
        upsert_email_metadata,
    )

    stream = await create_stream(kind=StreamKind.email, url="imap://reset.example.com")
    ledger_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 40, 7, "<reset@example.com>", ("\\Seen",)),
    )

    assert await mark_stale_email_locations(stream.id, "INBOX", 41) == 1

    async with async_session() as session:
        location = (
            await session.execute(
                select(EmailMessageLocation).where(
                    EmailMessageLocation.ledger_id == ledger_id
                )
            )
        ).scalar_one()
    assert location.present is False
    assert await select_skipped_email_locations(stream.id, limit=10) == []


@pytest.mark.asyncio
async def test_starred_poll_never_fetches_a_body_for_unflagged_metadata():
    """The default strategy persists an unflagged message without AI/body work."""
    from hermione.streams.service import _poll_email_stream

    stream = await create_stream(
        kind=StreamKind.email,
        url="imap://selective.example.com",
        config={"username": "ada@example.com", "mailboxes": ["INBOX"]},
    )
    conn = SimpleNamespace(logout=AsyncMock())
    metadata = ImapMetadataPoll(
        records=(ImapMessageMetadata("INBOX", 2, 9, "<skip@example.com>", ("\\Seen",)),),
        cursor={"uidvalidity": 2, "highest_uid": 9, "pending_metadata_uids": [], "resync": None},
    )

    with (
        patch(
            "hermione.streams.service.resolve_stream_secret",
            new=AsyncMock(return_value="secret"),
        ),
        patch("hermione.ingest.streams.imap.connect_imap", new=AsyncMock(return_value=conn)),
        patch(
            "hermione.ingest.streams.imap.poll_imap_metadata",
            new=AsyncMock(return_value=metadata),
        ),
        patch("hermione.ingest.streams.imap.refresh_imap_flags", new=AsyncMock(return_value={})),
        patch("hermione.streams.service._capture_pending_email", new=AsyncMock()) as capture,
        patch("hermione.streams.service.record_stream_success", new=AsyncMock()),
    ):
        await _poll_email_stream(stream)

    capture.assert_not_awaited()
    async with async_session() as session:
        ledger = (
            await session.execute(
                select(StreamTriageLedger).where(StreamTriageLedger.stream_id == stream.id)
            )
        ).scalar_one()
    assert ledger.disposition == TriageDisposition.skipped
    assert ledger.document_id is None


@pytest.mark.asyncio
async def test_disabled_email_stream_does_not_enter_the_poller():
    """A force-poll job queued before disablement must become a no-op."""
    from hermione.models.knowledge import Stream
    from hermione.streams.service import poll_email_stream

    stream = await create_stream(kind=StreamKind.email, url="imap://disabled.example.com")
    async with async_session() as session:
        await session.execute(update(Stream).where(Stream.id == stream.id).values(enabled=False))
        await session.commit()

    with patch("hermione.streams.service._poll_email_stream", new=AsyncMock()) as poller:
        await poll_email_stream(stream)

    poller.assert_not_awaited()


@pytest.mark.asyncio
async def test_selective_poll_counts_multiple_mailbox_errors_as_one_failed_poll():
    """Failure thresholds count consecutive polls, not mailboxes within one poll."""
    from hermione.streams.service import _poll_email_stream

    stream = await create_stream(
        kind=StreamKind.email,
        url="imap://failure-count.example.com",
        config={
            "username": "ada@example.com",
            "mailboxes": ["INBOX", "Archive"],
        },
    )
    conn = SimpleNamespace(logout=AsyncMock())

    with (
        patch(
            "hermione.streams.service.resolve_stream_secret",
            new=AsyncMock(return_value="secret"),
        ),
        patch("hermione.ingest.streams.imap.connect_imap", new=AsyncMock(return_value=conn)),
        patch(
            "hermione.ingest.streams.imap.poll_imap_metadata",
            new=AsyncMock(side_effect=RuntimeError("mailbox unavailable")),
        ),
        patch("hermione.streams.service.record_stream_failure", new=AsyncMock()) as failure,
        patch("hermione.streams.service.record_stream_success", new=AsyncMock()) as success,
    ):
        await _poll_email_stream(stream)

    failure.assert_awaited_once_with(stream.id, "mailbox unavailable", threshold=5)
    success.assert_not_awaited()


@pytest.mark.asyncio
async def test_pending_capture_completes_existing_document_without_second_ingest():
    """The post-document crash boundary links an existing document and skips enrichment."""
    from hermione.streams.service import _capture_pending_email
    from hermione.triage.service import claim_pending_email_captures, upsert_email_metadata

    stream = await create_stream(
        kind=StreamKind.email,
        url="imap://crash.example.com",
        config={"username": "ada@example.com"},
    )
    ledger_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 8, 99, "<crash@example.com>", ("\\Flagged",)),
    )
    claims = await claim_pending_email_captures(stream.id, limit=1)
    existing_document = uuid.uuid4()
    async with async_session() as session:
        source = Source(name="email")
        session.add(source)
        await session.flush()
        session.add(
            Document(
                id=existing_document,
                title="already created",
                content_type="text/plain",
                source_id=source.id,
                stream_id=stream.id,
                external_id="<crash@example.com>",
            )
        )
        await session.commit()

    with patch("hermione.streams.service.ingest_stream_item", new=AsyncMock()) as ingest:
        result = await _capture_pending_email(stream, claims[0], conn=SimpleNamespace())

    ingest.assert_not_awaited()
    assert result.indexed is True
    assert result.body_fetched is False
    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id)
    assert ledger is not None
    assert ledger.disposition == TriageDisposition.indexed
    assert ledger.document_id == existing_document


@pytest.mark.asyncio
async def test_signal_recheck_fetches_flags_only_and_never_a_message_body():
    """Rechecks must use a flags-only UID FETCH over a quoted logical mailbox."""
    from hermione.ingest.streams.imap import refresh_imap_flags

    conn = SimpleNamespace(
        select=AsyncMock(
            return_value=SimpleNamespace(
                result="OK", lines=[b"[UIDVALIDITY 22] UIDs valid", b"2 EXISTS"]
            )
        ),
        uid=AsyncMock(
            return_value=SimpleNamespace(
                result="OK",
                lines=[
                    b"1 FETCH (UID 7 FLAGS (\\Seen \\Flagged))",
                    b"2 FETCH (UID 8 FLAGS ())",
                ],
            )
        ),
    )

    flags = await refresh_imap_flags(conn, "inbox", 22, [7, 8])

    assert flags == {7: ("\\Seen", "\\Flagged"), 8: ()}
    conn.select.assert_awaited_once_with('"INBOX"')
    conn.uid.assert_awaited_once_with("FETCH", "7:8", "(UID FLAGS)")


@pytest.mark.asyncio
async def test_signal_recheck_rejects_a_stale_uidvalidity_namespace():
    """An old locator UID must never be interpreted in a replacement mailbox epoch."""
    from hermione.ingest.streams.imap import refresh_imap_flags

    conn = SimpleNamespace(
        select=AsyncMock(
            return_value=SimpleNamespace(
                result="OK", lines=[b"[UIDVALIDITY 23] UIDs valid", b"2 EXISTS"]
            )
        ),
        uid=AsyncMock(),
    )

    with pytest.raises(RuntimeError, match="UIDVALIDITY changed"):
        await refresh_imap_flags(conn, "INBOX", 22, [7])

    conn.uid.assert_not_awaited()


@pytest.mark.asyncio
async def test_selective_body_capture_validates_uidvalidity_and_uses_peek():
    """Claimed bodies are read from the recorded UID namespace without setting Seen."""
    from hermione.streams.service import _capture_pending_email
    from hermione.triage.service import claim_pending_email_captures, upsert_email_metadata

    stream = await create_stream(kind=StreamKind.email, url="imap://body.example.com")
    ledger_id = await upsert_email_metadata(
        stream.id,
        ImapMessageMetadata("INBOX", 31, 7, None, ("\\Flagged",)),
    )
    claim = (await claim_pending_email_captures(stream.id, limit=1))[0]
    raw_rfc822 = b"Subject: Captured\n\nBody"
    conn = SimpleNamespace(
        select=AsyncMock(
            return_value=SimpleNamespace(
                result="OK", lines=[b"[UIDVALIDITY 31] UIDs valid", b"1 EXISTS"]
            )
        ),
        uid=AsyncMock(
            return_value=SimpleNamespace(result="OK", lines=[b"1 FETCH", raw_rfc822])
        ),
    )
    document_id = uuid.uuid4()
    acquired = SimpleNamespace(
        meta={"external_id": "31:7"}, raw_bytes=b"Body", content_type="text/plain"
    )

    with (
        patch(
            "hermione.ingest.streams.imap.acquire_email_message",
            new=AsyncMock(return_value=acquired),
        ),
        patch(
            "hermione.streams.service.ingest_stream_item",
            new=AsyncMock(return_value=document_id),
        ),
        patch(
            "hermione.streams.service.ingest_email_attachments", new=AsyncMock(return_value=[])
        ) as attachments,
        patch(
            "hermione.triage.service.complete_pending_email_capture", new=AsyncMock()
        ) as complete,
    ):
        result = await _capture_pending_email(stream, claim, conn=conn)

    assert result.indexed is True
    assert result.body_fetched is True
    conn.uid.assert_awaited_once_with("FETCH", "7", "(BODY.PEEK[])")
    assert acquired.meta["external_id"] == claim.external_id
    assert claim.external_id.startswith("imap-fallback:v1:")
    attachments.assert_awaited_once_with(
        raw_rfc822, parent_document_id=document_id, parent_meta=acquired.meta
    )
    complete.assert_awaited_once_with(ledger_id, document_id)


@pytest.mark.asyncio
async def test_explicit_capture_all_retains_the_existing_triage_poller():
    """Only an explicit opt-in reaches the legacy all-mail path."""
    from hermione.streams.service import _poll_email_stream

    stream = await create_stream(
        kind=StreamKind.email,
        url="imap://all.example.com",
        config={"email_capture": {"strategy": "all"}},
    )
    with (
        patch("hermione.streams.service._poll_all_email_stream", new=AsyncMock()) as all_poller,
        patch(
            "hermione.streams.service._poll_selective_email_stream", new=AsyncMock()
        ) as selective,
    ):
        await _poll_email_stream(stream)

    all_poller.assert_awaited_once_with(stream)
    selective.assert_not_awaited()
