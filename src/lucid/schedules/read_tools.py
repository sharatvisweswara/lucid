"""Read-only Lucid operations shared by a scheduled run and its Chat continuations."""

import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from lucid.schedules import evidence
from lucid.schedules.profiles import ScheduleExecutionError
from lucid.schedules.schemas import account_ref


class ToolInputError(ValueError):
    """A bounded, safe correction for model-supplied tool arguments."""


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class CursorPage(Args):
    cursor: str | None = Field(default=None, pattern=r"^[0-9a-f]{24}$")
    limit: int = Field(default=6, ge=1, le=16)


class Search(CursorPage):
    source: str | None = Field(default=None, max_length=12)
    kind: str | None = Field(default=None, max_length=40)
    query: str = Field(default="", max_length=240)
    amount: str | None = Field(default=None, pattern=r"^-?\d{1,12}(\.\d{1,6})?$")
    currency: str | None = Field(default=None, max_length=12)
    on_or_after: str | None = Field(default=None, max_length=10)
    before: str | None = Field(default=None, max_length=10)
    category: str | None = Field(default=None, max_length=80)


class Detail(Args):
    reference: int = Field(ge=1)
    offset: int = Field(default=0, ge=0, le=1000000)


class Insights(Args):
    reference: int = Field(ge=1)
    offset: int = Field(default=0, ge=0, le=10000)


class Related(CursorPage):
    reference: int = Field(ge=1)
    relation: Literal["linked", "shared_entity", "amount", "merchant"]
    source: str | None = Field(default=None, max_length=12)


OPERATIONS = {
    "inspect_record": (
        Insights,
        (
            "Read a granted record’s stored summary, entity mentions, effective "
            "extracted fields and categories. These are attributed claims, not proof. "
            "Use next_offset for another page."
        ),
    ),
    "list_sources": (
        Args,
        (
            "List granted local sources, their date basis, last successful acquisition,"
            " history warnings and record counts within this run's time window."
        ),
    ),
    "search_records": (
        Search,
        (
            "Search the granted records. Filters include source handle, kind, "
            "case-insensitive literal query, exact signed bank amount/currency and "
            "narrower local dates. Returns numbered previews and next_cursor. Omit "
            "filters to browse."
        ),
    ),
    "read_record": (
        Detail,
        (
            "Read a numbered record returned by a tool. For long text, pass its "
            "next_offset to continue."
        ),
    ),
    "correlate_records": (
        Related,
        (
            "Find scoped records linked to the numbered record, mentioning a shared "
            "entity, matching its posted amount, or containing its merchant name. "
            "Matches are leads, not proof. Use source to constrain the target."
        ),
    ),
}


def tool_schema(model):
    """Advertise optional arguments by omission. Small local models copy null placeholders."""
    schema = model.model_json_schema()
    schema.pop("title", None)
    for field in schema["properties"].values():
        field.pop("title", None)
        field.pop("default", None)
        if "anyOf" in field:
            field.update(next(v for v in field.pop("anyOf") if v.get("type") != "null"))
    return schema


def definitions():
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": tool_schema(args),
            },
        }
        for name, (args, desc) in OPERATIONS.items()
    ]


def basis_for(kind, basis):
    if basis == "source":
        return {"email": "received", "plaid": "posted"}.get(kind, "captured")
    return basis


async def start(session, snapshot, start, end):
    await evidence.admitted_streams(session, snapshot["scope"])
    return {
        "read_protocol": 2,
        "view": await session.scalar(text("SELECT pg_current_snapshot()::text")),
        "captured_at": datetime.now(UTC).isoformat(),
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "records": [],
        "sources": [],
        "pairs": [],
        "coverage": {},
        "local_only": False,
    }


# The corpus is filtered in SQL. Only the projection requested by the individual
# operation leaves PostgreSQL; a count does not hydrate documents or observations.
CORPUS = """
WITH latest AS (
    SELECT DISTINCT ON (o.stream_id,o.external_id) o.*,o.xmin::text::xid8 AS source_xid
    FROM source_observations o
    WHERE o.record_type='transaction' AND o.stream_id=ANY(CAST(:banks AS uuid[]))
    ORDER BY o.stream_id,o.external_id,o.id DESC
), corpus AS (
    SELECT d.id, d.stream_id, coalesce(s.kind::text,origin.name) AS kind,
        d.evidence_generation AS generation,
        left(coalesce(d.title,''),160) AS title, coalesce(d.normalized_content,'') AS body,
        CASE WHEN d.stream_id=ANY(CAST(:received AS uuid[]))
             THEN timezone(:zone,CAST(d.source_meta->>'received_at' AS timestamptz))::date
             ELSE timezone(:zone,d.created_at)::date END AS day,
        NULL::text AS category, NULL::text AS amount, NULL::text AS currency, NULL::text AS
        merchant,
        NULL::bigint AS observation, NULL::text AS fingerprint, NULL::text AS account
    FROM documents d JOIN sources origin ON origin.id=d.source_id
    LEFT JOIN streams s ON s.id=d.stream_id
    WHERE d.archived_at IS NULL AND d.status='ready'
      AND pg_visible_in_snapshot(d.xmin::text::xid8, CAST(:view AS pg_snapshot))
      AND ((CAST(:local_library AS boolean) AND d.stream_id IS NULL AND d.external_id IS NULL
        AND (origin.name IN ('file','note','url') OR
            (origin.name='email' AND (d.source_meta @> jsonb_build_object('eml_import',true)
             OR (d.source_meta @> jsonb_build_object('email_attachment',true) AND EXISTS (
                SELECT 1 FROM documents parent
                WHERE parent.id::text=d.source_meta->>'parent_email_document_id'
                  AND parent.source_id=d.source_id AND parent.stream_id IS NULL
                  AND parent.external_id IS NULL
                  AND parent.archived_at IS NULL AND parent.status='ready'
                  AND pg_visible_in_snapshot(parent.xmin::text::xid8, CAST(:view AS pg_snapshot))
                  AND parent.source_meta @> jsonb_build_object('eml_import',true))))))
        AND d.created_at>=:start AND d.created_at<:end)
        OR (d.stream_id=ANY(CAST(:captured AS uuid[])) AND d.created_at>=:start AND
      d.created_at<:end)
        OR (d.stream_id=ANY(CAST(:received AS uuid[]))
        AND d.source_meta->>'received_at_source'='imap_internaldate'
        AND d.source_meta->>'received_at'>=:received_start AND
        d.source_meta->>'received_at'<:received_end))
    UNION ALL
    SELECT d.id,d.stream_id,'plaid',d.evidence_generation,
        left(coalesce(nullif(l.payload->>'merchant',''),nullif(l.payload->>'description',''),
        'Transaction'),160),
        concat_ws(' ', 'Posted',l.payload->>'date','Account-holder amount',
        l.payload->>'account_holder_amount',
            coalesce(l.payload->>'currency',l.payload->>'unofficial_currency'),
            l.payload->>'merchant',l.payload->>'description'),
        CAST(l.payload->>'date' AS date),concat_ws(' ',
        l.payload->'personal_finance_category'->>'primary',
        l.payload->'personal_finance_category'->>'detailed',
        l.payload->>'merchant_category_code'),l.payload->>'account_holder_amount',
        coalesce(l.payload->>'currency',l.payload->>'unofficial_currency'),
        l.payload->>'merchant',
        l.id,l.fingerprint,l.payload->>'account_id'
    FROM latest l JOIN documents d ON d.id=l.document_id AND d.stream_id=l.stream_id AND
    d.external_id=l.external_id
    WHERE d.archived_at IS NULL AND d.status='ready' AND
    d.source_meta->>'observation_fingerprint'=l.fingerprint
      AND pg_visible_in_snapshot(l.source_xid, CAST(:view AS pg_snapshot))
      AND pg_visible_in_snapshot(d.xmin::text::xid8, CAST(:view AS pg_snapshot))
      AND l.payload->>'status'='posted' AND l.payload->>'date'>=:posted_start AND
      l.payload->>'date'<:posted_end
      AND EXISTS(SELECT 1 FROM jsonb_each(CAST(:accounts AS jsonb)) a
                 WHERE a.key=l.stream_id::text AND a.value ? (l.payload->>'account_id'))
)
"""

COLUMNS = (
    "id,stream_id,kind,generation,title,day,category,amount,currency,merchant,"
    "observation,fingerprint,account"
)


def amount_pattern(amount, currency):
    """Match an unsigned or same-direction monetary token with an explicit ISO currency."""
    if not currency or not re.fullmatch(r"[A-Z]{3}", currency):
        return None
    value = Decimal(amount)
    magnitude = format(abs(value), "f")
    integer, _, fraction = magnitude.partition(".")
    fraction = fraction.rstrip("0")
    number = integer + (r"\." + fraction + "0*" if fraction else r"(\.0+)?")
    sign = "[-]?" if value < 0 else "[+]?"
    # An absent sign in an email receipt does not establish money direction.
    # Do not interpret a bare dollar sign as a particular country's currency.
    token = f"({sign}{number}[[:space:]]+{currency}|{currency}[[:space:]]+{sign}{number})"
    return "(?<![[:alnum:]_.,+−-])" + token + "(?![[:alnum:]_+−-]|[.,][0-9])"


class LibraryReads:
    def __init__(self, snapshot, manifest, streams, accounts):
        self.manifest = manifest
        self.hosted_nonfinancial_only = snapshot["scope"].get("hosted_nonfinancial_only", False)
        self.local_library = bool(
            snapshot["scope"].get("local_library") and not self.hosted_nonfinancial_only
        )
        self.streams = {
            f"source_{i}": s
            for i, ident in enumerate(snapshot["scope"]["stream_ids"], 1)
            for s in streams
            if str(s.id) == str(ident)
        }
        self.handles = {s.id: handle for handle, s in self.streams.items()}
        if self.local_library:
            self.handles[None] = "library"
        self.bases = {
            s.id: basis_for(s.kind.value, snapshot["scope"]["time_basis"]) for s in streams
        }
        start, end = (
            datetime.fromisoformat(manifest[key]) for key in ("window_start", "window_end")
        )
        zone = ZoneInfo(snapshot["timezone"])
        self.params = {
            "local_library": self.local_library,
            "captured": [i for i, b in self.bases.items() if b == "captured"],
            "received": [i for i, b in self.bases.items() if b == "received"],
            "banks": list(accounts),
            "accounts": json.dumps({str(i): list(v) for i, v in accounts.items()}),
            "start": start,
            "end": end,
            "received_start": start.astimezone(UTC).isoformat(timespec="seconds"),
            "received_end": end.astimezone(UTC).isoformat(timespec="seconds"),
            "zone": str(zone),
            "posted_start": start.astimezone(zone).date().isoformat(),
            "posted_end": end.astimezone(zone).date().isoformat(),
            "view": manifest["view"],
        }

    async def rows(self, session, statement, **params):
        return (
            (await session.execute(text(CORPUS + statement), self.params | params))
            .mappings()
            .all()
        )

    async def coverage(self, session):
        if self.hosted_nonfinancial_only:
            # Helpful discovery without names, account identifiers, private timing or aggregate
            # counts from a mixed mailbox. Coverage totals for the local corpus stay private.
            sources = [
                {"source": handle, "kind": s.kind.value, "time_basis": self.bases[s.id]}
                for handle, s in self.streams.items()
            ]
            reviewed = len(self.manifest["records"])
            self.manifest.update(
                sources=sources,
                coverage={
                    "eligible_count": reviewed,
                    "reviewed_count": reviewed,
                    "partial": True,
                    "hosted_nonfinancial_only": True,
                },
            )
            return sources
        counts = {
            row["stream_id"]: row["n"]
            for row in await self.rows(
                session, "SELECT stream_id,count(*) n FROM corpus GROUP BY stream_id"
            )
        }
        sources = []
        now = datetime.now(UTC)
        for handle, s in self.streams.items():
            allowed = json.loads(self.params["accounts"]).get(str(s.id), [])
            by_account = (s.cursor or {}).get("accounts", {})
            from lucid.streams.plaid_display import selected_accounts

            labels = selected_accounts(s) if s.kind.value == "plaid" else []
            accounts = [
                {"ref": account_ref(s.id, key), "name": label["name"]}
                for key, label in zip(
                    ((s.config or {}).get("account_ids", []) if s.kind.value == "plaid" else []),
                    labels or [],
                    strict=True,
                )
                if key in allowed
            ]
            sources.append(
                {
                    "source": handle,
                    "name": (s.title or s.kind.value)[:160],
                    "stream": str(s.id),
                    "kind": s.kind.value,
                    "time_basis": self.bases[s.id],
                    "accounts": accounts,
                    "last_success": s.last_success_at.isoformat() if s.last_success_at else None,
                    "stale": not s.enabled
                    or bool(s.consecutive_failures)
                    or not s.last_success_at
                    or (now - s.last_success_at).total_seconds()
                    > max(3600, 2 * s.poll_interval_seconds),
                    "history_incomplete": any(
                        (by_account.get(a) or {}).get("update_status")
                        != "HISTORICAL_UPDATE_COMPLETE"
                        for a in allowed
                    ),
                    "eligible": counts.get(s.id, 0),
                }
            )
        if self.local_library:
            sources.append(
                {
                    "source": "library",
                    "kind": "library",
                    "name": "Library uploads, notes and URLs",
                    "time_basis": "captured",
                    "accounts": [],
                    "last_success": None,
                    "stale": False,
                    "history_incomplete": False,
                    "eligible": counts.get(None, 0),
                }
            )
        total = sum(counts.values())
        reviewed = len(self.manifest["records"])
        unknown = await session.scalar(
            text("""SELECT count(*) FROM documents d WHERE d.stream_id=ANY(CAST(:received AS
uuid[]))
            AND d.archived_at IS NULL AND d.status='ready' AND
            pg_visible_in_snapshot(d.xmin::text::xid8, CAST(:view AS pg_snapshot))
            AND (d.source_meta->>'received_at_source'='imap_internaldate' AND
            d.source_meta->>'received_at' IS NOT NULL) IS NOT TRUE"""),
            self.params,
        )
        coverage = {
            "eligible_count": total,
            "reviewed_count": reviewed,
            "omitted_count": max(0, total - reviewed),
            "unknown_received_time": unknown,
            "stale_sources": sum(s["stale"] for s in sources),
            "incomplete_sources": sum(s["history_incomplete"] for s in sources),
        }
        coverage["partial"] = any(
            coverage[k]
            for k in (
                "omitted_count",
                "unknown_received_time",
                "stale_sources",
                "incomplete_sources",
            )
        )
        self.manifest.update(sources=sources, coverage=coverage)
        return sources

    def reference(self, number):
        if number > len(self.manifest["records"]):
            raise ToolInputError("Use a reference already returned by a read operation.")
        return self.manifest["records"][number - 1]

    def remember(self, row):
        records = self.manifest["records"]
        for i, r in enumerate(records, 1):
            if r["id"] == str(row["id"]):
                if (
                    r["generation"] != row["generation"]
                    or r.get("observation_fingerprint") != row["fingerprint"]
                ):
                    raise ScheduleExecutionError("evidence_scope_changed")
                return i
        if len(records) >= 256:
            raise ScheduleExecutionError("evidence_budget_exceeded")
        extras = {}
        if row["observation"]:
            extras = {
                "observation": row["observation"],
                "observation_fingerprint": row["fingerprint"],
                "account": account_ref(row["stream_id"], row["account"]),
            }
        records.append(
            evidence._record(
                row["id"],
                row["stream_id"],
                row["generation"],
                row["title"],
                row["excerpt"][:700],
                row["day"],
                **extras,
            )
        )
        return len(records)

    async def call(self, session, name, arguments):
        if name not in OPERATIONS:
            raise ToolInputError("This operation is unavailable. Use a listed read operation.")
        try:
            shape = OPERATIONS[name][0]
            supplied = json.loads(arguments)
            if not isinstance(supplied, dict):
                raise TypeError
            # An empty optional or incidental null field cannot select records.
            # Preserve every meaningful value so unknown filters are rejected.
            supplied = {
                k: v
                for k, v in supplied.items()
                if not (
                    v is None
                    or isinstance(v, str)
                    and v.strip().lower() in {"", "null"}
                    and (k not in shape.model_fields or not shape.model_fields[k].is_required())
                )
            }
            for key in {"reference", "limit", "offset"} & supplied.keys():
                value = supplied[key]
                if (
                    isinstance(value, str)
                    and value.isascii()
                    and value.isdigit()
                    and len(value) <= 7
                ):
                    supplied[key] = int(value)
            args = shape.model_validate(supplied)
        except (TypeError, ValidationError, json.JSONDecodeError):
            raise ToolInputError("Arguments do not match the read operation schema.") from None
        if isinstance(args, Insights):
            from lucid.schedules.record_insights import inspect

            record = self.reference(args.reference)
            return await inspect(session, self, record, args.reference, args.offset), [
                args.reference
            ]
        if name == "list_sources":
            return {
                "sources": [
                    {k: v for k, v in s.items() if k != "stream"}
                    for s in await self.coverage(session)
                ]
            }, []
        filters = ["TRUE"]
        params = {}
        if args_source := getattr(args, "source", None):
            if args_source == "library" and self.local_library:
                filters.append("stream_id IS NULL")
            elif args_source in self.streams:
                filters.append("stream_id=:source_id")
                params["source_id"] = self.streams[args_source].id
            else:
                raise ToolInputError("Choose a source from list_sources.")
        if isinstance(args, Search):
            if args.query:
                filters.append("strpos(lower(title||' '||body),lower(:needle))>0")
                params["needle"] = args.query
            if args.category:
                filters.append("strpos(lower(category),lower(:category))>0")
                params["category"] = args.category
            for field in ("currency", "kind"):
                if value := getattr(args, field):
                    filters.append(f"lower({field})=lower(:{field})")
                    params[field] = value
            if args.amount is not None:
                filters.append("CAST(amount AS numeric)=CAST(:amount AS numeric)")
                params["amount"] = args.amount
            for field, op in (("on_or_after", ">="), ("before", "<")):
                if value := getattr(args, field):
                    try:
                        params[field] = date.fromisoformat(value)
                    except ValueError:
                        raise ToolInputError("Dates must use YYYY-MM-DD.") from None
                    filters.append(f"day {op} :{field}")
        else:
            seed = self.reference(args.reference)
            params["anchor"] = UUID(seed["id"])
            if isinstance(args, Detail):
                filters.append("id=:anchor")
            else:
                filters.append("id<>:anchor")
                if args.relation == "linked":
                    filters.append("""EXISTS(SELECT 1 FROM links l WHERE
pg_visible_in_snapshot(l.source_xid,CAST(:view AS pg_snapshot))
                        AND ((l.from_document_id=:anchor AND l.to_document_id=corpus.id) OR
                        (l.to_document_id=:anchor AND l.from_document_id=corpus.id)))""")
                elif args.relation == "shared_entity":
                    filters.append("""EXISTS(SELECT 1 FROM document_entities a JOIN
document_entities b USING(entity_id)
                        WHERE a.document_id=:anchor AND b.document_id=corpus.id
                        AND pg_visible_in_snapshot(a.xmin::text::xid8,CAST(:view AS pg_snapshot))
                        AND pg_visible_in_snapshot(b.xmin::text::xid8,CAST(:view AS
                        pg_snapshot)))""")
                elif args.relation == "amount":
                    anchors = await self.rows(
                        session,
                        "SELECT amount,currency FROM corpus WHERE id=:anchor",
                        anchor=params["anchor"],
                    )
                    if not anchors:
                        raise ScheduleExecutionError("evidence_scope_changed")
                    anchor = anchors[0]
                    params.update(
                        anchor_amount=anchor["amount"], anchor_currency=anchor["currency"]
                    )
                    params["money_token"] = (
                        amount_pattern(anchor["amount"], anchor["currency"])
                        if anchor["amount"]
                        else None
                    )
                    filters.append("""(
                        (amount IS NOT NULL AND currency=:anchor_currency
                         AND CAST(amount AS numeric)=CAST(:anchor_amount AS numeric))
                        OR (amount IS NULL AND (title||' '||body) ~* CAST(:money_token AS text))
                    )""")
                else:
                    filters.append("""EXISTS(SELECT 1 FROM corpus anchor WHERE anchor.id=:anchor
                        AND nullif(anchor.merchant,'') IS NOT NULL
                        AND strpos(lower(corpus.title||' '||corpus.body),
                                   lower(anchor.merchant))>0)""")
        key = evidence._digest(name + args.model_dump_json(exclude={"cursor", "limit"}))
        cursors = self.manifest.setdefault("cursors", {})
        if cursor := getattr(args, "cursor", None):
            saved = cursors.get(cursor)
            if not saved or saved["filter"] != key:
                raise ToolInputError("Use the cursor from this operation and the same filters.")
            filters.append("(day,id)>(:last_day,:last_id)")
            params.update(last_day=date.fromisoformat(saved["day"]), last_id=UUID(saved["id"]))
        where = " WHERE " + " AND ".join(filters)
        detail = isinstance(args, Detail)
        width = 2048 if detail else 240
        params.update(
            start_char=args.offset + 1 if detail else 1,
            width=width,
            page=1 if detail else args.limit + 1,
        )
        statement = (
            "SELECT "
            + COLUMNS
            + (
                ", substring(body FROM :start_char FOR :width) AS excerpt, "
                "length(body) AS size FROM corpus"
            )
            + where
        )
        order = " ORDER BY day,id LIMIT :page"
        if self.hosted_nonfinancial_only:
            from lucid.ingest.policy import cleared_document_ids

            # Screen the entire page against stored source provenance and classification before
            # producing previews or pagination. A cursor signifies a further *cleared* record.
            rows = []
            resume = ""
            needed = params["page"]
            params["page"] = 64
            while len(rows) < needed:
                candidates = await self.rows(session, statement + resume + order, **params)
                if not candidates:
                    break
                admitted = await cleared_document_ids(session, {r["id"] for r in candidates})
                rows.extend(r for r in candidates if r["id"] in admitted)
                if len(candidates) < params["page"]:
                    break
                resume = " AND (day,id)>(:scanned_day,:scanned_id)"
                params.update(scanned_day=candidates[-1]["day"], scanned_id=candidates[-1]["id"])
            rows = rows[:needed]
        else:
            rows = await self.rows(session, statement + order, **params)
        if detail and not rows:
            raise ScheduleExecutionError("evidence_scope_changed")
        refs = []
        results = []
        for row in rows if detail else rows[: args.limit]:
            n = self.remember(row)
            refs.append(n)
            if detail:
                record = self.manifest["records"][n - 1]
                record.setdefault("read_segments", {})[str(args.offset)] = {
                    "text": row["excerpt"],
                    "sha256": evidence._digest(row["excerpt"]),
                }
            item = {
                "reference": n,
                "source": self.handles[row["stream_id"]],
                "kind": row["kind"],
                "date": str(row["day"]),
                "title": row["title"],
                "text": row["excerpt"],
            }
            if isinstance(args, Related) and args.relation == "amount":
                item["basis"] = (
                    "Exact signed posting amount and currency"
                    if row["amount"] is not None
                    else "Text contains amount and explicit currency; posting direction unverified"
                )
            if row["observation"]:
                item.update(
                    amount=row["amount"],
                    currency=row["currency"],
                    merchant=row["merchant"],
                    category=row["category"] or None,
                    account=account_ref(row["stream_id"], row["account"]),
                )
            if detail:
                item["next_offset"] = (
                    args.offset + width if args.offset + width < row["size"] else None
                )
            else:
                item["has_more_text"] = row["size"] > width
            results.append(item)
        cursor = None
        if not detail and len(rows) > args.limit:
            last = rows[args.limit - 1]
            saved = {"filter": key, "day": str(last["day"]), "id": str(last["id"])}
            cursor = evidence._digest(self.manifest["view"] + json.dumps(saved, sort_keys=True))[
                :24
            ]
            cursors[cursor] = saved
        return {"records": results, "next_cursor": cursor}, refs
