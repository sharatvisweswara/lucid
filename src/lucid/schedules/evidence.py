"""Snapshot only admitted local evidence in the selected streams and calendar window."""

import hashlib
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select
from sqlalchemy import text as sql_text

from lucid.db import async_session
from lucid.models.knowledge import Document, DocumentStatus, SourceObservation, Stream
from lucid.schedules.profiles import ScheduleExecutionError

MAX_RECORDS = 64
MAX_EXCERPT = 700
MAX_PAIRS = 48


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def connected_accounts(stream):
    """Pausing acquisition retains local history; revoked bank access drops the grant."""
    from lucid.ingest.streams.plaid import PAUSE_REASONS

    if stream.last_error in {PAUSE_REASONS["item_removed"], PAUSE_REASONS["authentication"]}:
        return ()
    states = (stream.cursor or {}).get("accounts") or {}
    return [
        key
        for key in (stream.config or {}).get("account_ids") or ()
        if (states.get(key) or {}).get("error")
        not in {"account_unavailable", "item_removed", "authentication"}
    ]


async def automatic_scope(session, *, hosted):
    """Freeze one occurrence’s roster. Private connectors and standalone uploads stay local."""
    from lucid.ingest.policy import FINANCIAL_SOURCES
    from lucid.schedules.schemas import account_ref

    streams = await session.scalars(select(Stream).order_by(Stream.created_at, Stream.id))
    ids, accounts = [], []
    for stream in streams:
        if hosted and stream.kind.value in FINANCIAL_SOURCES:
            continue
        if stream.kind.value == "plaid":
            keys = connected_accounts(stream)
            if not keys:
                continue
            accounts.extend(account_ref(stream.id, k) for k in keys)
        ids.append(str(stream.id))
    return {
        "automatic": True,
        "stream_ids": ids,
        "account_ids": accounts,
        "time_basis": "source",
        "local_library": not hosted,
        "hosted_nonfinancial_only": hosted,
    }


async def admitted_streams(session, scope):
    from lucid.schedules.schemas import account_ref

    ids = {uuid.UUID(str(v)) for v in scope["stream_ids"]}
    streams = list(await session.scalars(select(Stream).where(Stream.id.in_(ids))))
    if (not ids and not scope.get("automatic")) or len(streams) != len(ids):
        raise ScheduleExecutionError("source_unavailable")
    basis = scope["time_basis"]
    kinds = {s.kind.value for s in streams}
    if (basis == "received" and kinds != {"email"}) or (basis == "posted" and kinds != {"plaid"}):
        raise ScheduleExecutionError("source_scope_changed")
    if "plaid" in kinds and basis not in {"posted", "source"}:
        raise ScheduleExecutionError("select_posted_finance_scope")
    selected = set(scope.get("account_ids") or ())
    allowed = {}
    for s in streams:
        if s.kind.value == "plaid":
            allowed[s.id] = {a for a in connected_accounts(s) if account_ref(s.id, a) in selected}
    current = {account_ref(s, a) for s, accounts in allowed.items() for a in accounts}
    if current != selected or any(not v for v in allowed.values()):
        raise ScheduleExecutionError("account_scope_changed")
    return streams, allowed


def _record(doc_id, stream_id, generation, title, excerpt, when, **extra):
    return {
        "id": str(doc_id),
        "stream": str(stream_id),
        "generation": generation,
        "title": title[:160],
        "excerpt": excerpt,
        "sha256": _digest(excerpt),
        "date": str(when),
        **extra,
    }


async def _documents(session, streams, basis, window_start, window_end):
    conditions = [
        Document.stream_id.in_([s.id for s in streams]),
        Document.status == DocumentStatus.ready,
        Document.archived_at.is_(None),
    ]
    if basis == "received":
        stamp = Document.source_meta["received_at"].astext
        trusted = Document.source_meta["received_at_source"].astext == "imap_internaldate"
        unknown = await session.scalar(
            select(func.count())
            .select_from(Document)
            .where(*conditions, (trusted & stamp.is_not(None)).is_not(True))
        )
        start = window_start.astimezone(UTC).isoformat(timespec="seconds")
        end = window_end.astimezone(UTC).isoformat(timespec="seconds")
        conditions.extend([trusted, stamp >= start, stamp < end])
    else:
        stamp = Document.created_at
        unknown = 0
        conditions.extend([stamp >= window_start, stamp < window_end])
    eligible = await session.scalar(select(func.count()).select_from(Document).where(*conditions))
    statement = (
        select(
            Document.id,
            Document.stream_id,
            Document.evidence_generation,
            Document.title,
            func.left(func.coalesce(Document.normalized_content, ""), MAX_EXCERPT + 1),
            stamp,
            Document.source_meta["processing_policy"].astext,
        )
        .where(*conditions)
        .order_by(stamp, Document.id)
        .limit(MAX_RECORDS)
    )
    records = []
    clipped = 0
    restricted = False
    for doc, stream, generation, title, content, when, policy in await session.execute(statement):
        restricted |= policy == "local_only"
        clipped += len(content) > MAX_EXCERPT
        records.append(_record(doc, stream, generation, title, content[:MAX_EXCERPT], when))
    return (
        records,
        eligible,
        {"unknown_received_time": unknown, "truncated_excerpts": clipped},
        restricted,
        [],
    )


async def _postings(session, selected, start, end, zone):
    from lucid.schedules.schemas import account_ref

    o = SourceObservation
    # Select the newest observation before filtering status/date or an older version can reappear.
    newest = (
        select(o.id, o.stream_id, o.external_id, o.document_id, o.payload, o.fingerprint)
        .where(o.record_type == "transaction", o.stream_id.in_(selected))
        .distinct(o.stream_id, o.external_id)
        .order_by(o.stream_id, o.external_id, o.id.desc())
        .subquery()
    )
    f = newest.c.payload
    choices = [
        and_(newest.c.stream_id == sid, f["account_id"].astext.in_(accounts))
        for sid, accounts in selected.items()
    ]
    from sqlalchemy import or_

    cond = [
        or_(*choices),
        f["status"].astext == "posted",
        f["date"].astext >= start.astimezone(zone).date().isoformat(),
        f["date"].astext < end.astimezone(zone).date().isoformat(),
    ]
    count = await session.scalar(select(func.count()).select_from(newest).where(*cond))
    join = and_(
        Document.id == newest.c.document_id,
        Document.stream_id == newest.c.stream_id,
        Document.external_id == newest.c.external_id,
        Document.status == DocumentStatus.ready,
        Document.archived_at.is_(None),
        Document.source_meta["observation_fingerprint"].astext == newest.c.fingerprint,
    )
    rows = await session.execute(
        select(
            Document.id,
            Document.stream_id,
            Document.evidence_generation,
            newest.c.id,
            newest.c.fingerprint,
            f,
        )
        .select_from(newest)
        .join(Document, join)
        .where(*cond)
        .order_by(f["date"].astext, Document.id)
        .limit(MAX_RECORDS)
    )
    records = []
    groups = defaultdict(list)
    pairs = []
    pair_count = 0
    for doc, sid, generation, obs, fingerprint, facts in rows:
        currency = facts.get("currency") or facts.get("unofficial_currency")
        amount = facts["account_holder_amount"]
        posted = facts["date"]
        merchant = facts.get("merchant") or ""
        label = merchant or facts.get("description") or "Transaction"
        denomination = currency or "unknown currency"
        text = f"Posted {posted}. Account-holder amount {amount} {denomination}. {label}"
        ref = account_ref(sid, facts["account_id"])
        records.append(
            _record(
                doc,
                sid,
                generation,
                label,
                text[:MAX_EXCERPT],
                posted,
                account=ref,
                observation=obs,
                observation_fingerprint=fingerprint,
            )
        )
        if merchant.strip() and currency:
            day = date.fromisoformat(posted)
            group = groups[
                (sid, ref, currency, Decimal(amount), " ".join(merchant.casefold().split()))
            ]
            for previous, other in group:
                if timedelta(0) <= day - previous <= timedelta(days=2):
                    pair_count += 1
                    if len(pairs) < MAX_PAIRS:
                        pairs.append([other, str(doc)])
            group.append((day, str(doc)))
    return (
        records,
        count,
        {
            "duplicate_candidates": pair_count,
            "omitted_candidates": max(0, pair_count - len(pairs)),
        },
        True,
        pairs,
    )


async def capture(snapshot, start, end):
    scope = snapshot["scope"]
    async with async_session() as session:
        await session.execute(
            sql_text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        )
        streams, accounts = await admitted_streams(session, scope)
        # These values describe the local import as it stood when captured.
        now = datetime.now(UTC)
        status = [
            {
                "stream": str(s.id),
                "last_success": s.last_success_at.isoformat() if s.last_success_at else None,
                "stale": not s.enabled
                or bool(s.consecutive_failures)
                or not s.last_success_at
                or now - s.last_success_at
                > timedelta(seconds=max(2 * s.poll_interval_seconds, 3600)),
                "history_incomplete": s.kind.value == "plaid"
                and any(
                    ((s.cursor or {}).get("accounts", {}).get(account) or {}).get("update_status")
                    != "HISTORICAL_UPDATE_COMPLETE"
                    for account in accounts.get(s.id, ())
                ),
            }
            for s in streams
        ]
        if scope["time_basis"] == "posted":
            records, count, details, restricted, pairs = await _postings(
                session, accounts, start, end, ZoneInfo(snapshot["timezone"])
            )
        else:
            records, count, details, restricted, pairs = await _documents(
                session, streams, scope["time_basis"], start, end
            )
        coverage = {
            "eligible_count": count,
            "reviewed_count": len(records),
            "omitted_count": count - len(records),
            **details,
            "stale_sources": sum(bool(s["stale"]) for s in status),
            "incomplete_sources": sum(bool(s["history_incomplete"]) for s in status),
        }
        coverage["partial"] = bool(
            coverage["omitted_count"]
            or coverage["stale_sources"]
            or coverage["incomplete_sources"]
            or details.get("unknown_received_time")
            or details.get("truncated_excerpts")
            or details.get("omitted_candidates")
        )
        return {
            "records": records,
            "coverage": coverage,
            "sources": status,
            "pairs": pairs,
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "captured_at": now.isoformat(),
            "local_only": restricted
            or any(s.kind.value in {"plaid", "privacy", "teller"} for s in streams),
        }


async def check_access(session, snapshot, manifest):
    """Recheck scope even for an old transcript whose answer has no visible citations."""
    streams, accounts = await admitted_streams(session, snapshot["scope"])
    # Local uploads are never released to hosted scheduling models.
    local_library = bool(snapshot["scope"].get("local_library"))
    restricted = local_library or any(
        s.kind.value in {"plaid", "privacy", "teller"} for s in streams
    )
    if not manifest:
        return restricted
    expected = {uuid.UUID(r["id"]): r for r in manifest["records"]}
    allowed = {s.id for s in streams}
    docs = await session.execute(
        select(
            Document.id, Document.stream_id, Document.source_meta, Document.evidence_generation
        ).where(
            Document.id.in_(expected),
            or_(
                Document.stream_id.in_(allowed),
                Document.stream_id.is_(None) if local_library else False,
            ),
            Document.status == DocumentStatus.ready,
            Document.archived_at.is_(None),
        )
    )
    seen = set()
    for ident, stream, meta, current_generation in docs:
        r = expected[ident]
        seen.add(ident)
        if str(stream) != r["stream"]:
            raise ScheduleExecutionError("evidence_scope_changed")
        restricted |= (meta or {}).get("processing_policy") == "local_only"
        if manifest.get("read_protocol") == 2 and current_generation != r.get("generation"):
            raise ScheduleExecutionError("evidence_scope_changed")
        restricted |= not r.get("generation") or r["generation"] != current_generation
    if seen != set(expected):
        raise ScheduleExecutionError("evidence_scope_changed")
    if expected and manifest.get("read_protocol") == 2:
        from lucid.schedules.read_tools import LibraryReads

        library = LibraryReads(snapshot, manifest, streams, accounts)
        visible = await library.rows(
            session,
            "SELECT id, fingerprint FROM corpus WHERE id=ANY(CAST(:expected AS uuid[]))",
            expected=list(expected),
        )
        if {r["id"] for r in visible} != set(expected) or any(
            r["fingerprint"] != expected[r["id"]].get("observation_fingerprint") for r in visible
        ):
            raise ScheduleExecutionError("evidence_scope_changed")
    from lucid.ingest.policy import document_context_is_restricted

    return (
        restricted
        or manifest["local_only"]
        or await document_context_is_restricted(expected.keys(), session=session)
    )
