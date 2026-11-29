"""Project existing per-document analysis. Scheduled reads never request new analysis."""

import json
from uuid import UUID

from sqlalchemy import text

from lucid.models.knowledge import Document
from lucid.schedules import evidence
from lucid.schedules.profiles import ScheduleExecutionError
from lucid.understanding.corrections import effective


async def inspect(session, library, record, reference, offset):
    # Rejoin the granted relation before accessing derived data. Never use a
    # user- or model-supplied document ID to read the general library.
    ident = UUID(record["id"])
    if not await library.rows(session, "SELECT id FROM corpus WHERE id=:ident", ident=ident):
        raise ScheduleExecutionError("evidence_scope_changed")
    params = {"ident": ident, "view": library.manifest["view"]}
    fields = []
    note = await session.scalar(
        text("""
        SELECT left(coalesce(summary,abstract),1000) FROM summaries s
        WHERE document_id=:ident AND is_current
        AND pg_visible_in_snapshot(s.xmin::text::xid8, CAST(:view AS pg_snapshot))
        """),
        params,
    )
    if note:
        fields.append({"kind": "stored_summary", "value": note})
    # The graph's canonical identity may combine aliases from other sources.
    # Project only spellings/types recorded by this exact document generation.
    contexts = await session.scalars(
        text("""
        SELECT left(m.context,65537) FROM document_entities m
        WHERE m.document_id=:ident AND m.context IS NOT NULL
          AND pg_visible_in_snapshot(m.xmin::text::xid8,CAST(:view AS pg_snapshot))
        ORDER BY m.id LIMIT 257"""),
        params,
    )
    seen = set()
    partial = False
    for index, context in enumerate(contexts):
        if index == 256:
            partial = True
            break
        if len(context) > 65536:
            partial = True
            continue
        try:
            payload = json.loads(context)
        except (ValueError, RecursionError):
            continue
        if not isinstance(payload, dict) or payload.get("generation") != record["generation"]:
            continue
        mentions = payload.get("mentions")
        if not isinstance(mentions, list):
            continue
        for mention in mentions:
            if not isinstance(mention, dict):
                continue
            name, kind = mention.get("name"), mention.get("type")
            if (
                not isinstance(name, str)
                or not name.strip()
                or not isinstance(kind, str)
                or not kind.strip()
                or (name, kind) in seen
            ):
                continue
            if len(seen) == 256:
                partial = True
                break
            seen.add((name, kind))
            fields.append({"kind": "entity", "name": name[:160], "type": kind[:50]})
    # effective() uses current correction history. Refuse to project fields if
    # the effective state, decision, operation or its base revision postdates
    # the saved read view, including an undo. All reads share a read-only snapshot.
    drift = await session.scalar(
        text("""
        SELECT EXISTS (
            SELECT 1 FROM understanding_state s JOIN understanding_revisions r
            ON r.id=s.revision_id WHERE s.document_id=:ident AND
            (NOT pg_visible_in_snapshot(s.xmin::text::xid8,CAST(:view AS pg_snapshot))
             OR NOT pg_visible_in_snapshot(r.xmin::text::xid8,CAST(:view AS pg_snapshot)))
            UNION ALL
            SELECT 1 FROM understanding_corrections c
            JOIN understanding_revisions r ON r.id=c.revision_id
            LEFT JOIN understanding_correction_operations o ON o.decision_id=c.id
            WHERE c.document_id=:ident AND
            (NOT pg_visible_in_snapshot(c.xmin::text::xid8,CAST(:view AS pg_snapshot))
             OR NOT pg_visible_in_snapshot(r.xmin::text::xid8,CAST(:view AS pg_snapshot))
             OR (o.id IS NOT NULL AND NOT pg_visible_in_snapshot(o.xmin::text::xid8,
                                                               CAST(:view AS pg_snapshot))))
        )"""),
        params,
    )
    if drift:
        raise ScheduleExecutionError("evidence_scope_changed")
    current = await session.scalar(
        text("""
        SELECT r.id FROM understanding_state s JOIN understanding_revisions r ON r.id=s.revision_id
        JOIN documents d ON d.id=s.document_id WHERE d.id=:ident
        AND r.evidence_generation=d.evidence_generation
        AND pg_visible_in_snapshot(s.xmin::text::xid8,CAST(:view AS pg_snapshot))
        AND pg_visible_in_snapshot(r.xmin::text::xid8,CAST(:view AS pg_snapshot))
        """),
        params,
    )
    if current:
        # Use the same corrected interpretation surfaced by Lucid's document inspector.
        view = await effective(session, await session.get(Document, ident))
        if view and view["interpretation_id"] == str(current):
            report = view["report"]
            for category in report.get("selected_classes", []):
                fields.append({"kind": "classification", "class": category})
                for item in report.get("extraction", {}).get(category, {}).get("objects", []):
                    for label, value in (item.get("values") or {}).items():
                        if isinstance(value, (str, int, float, bool)):
                            fields.append(
                                {
                                    "kind": "extracted_field",
                                    "class": category,
                                    "field": label,
                                    "value": str(value)[:400],
                                    "origin": item.get("origin", "model"),
                                }
                            )
    page = fields[offset : offset + 8]
    result = {
        "reference": reference,
        "fields": page,
        "next_offset": offset + 8 if len(fields) > offset + 8 else None,
        "partial": partial,
    }
    digest = evidence._digest(json.dumps(result, sort_keys=True))
    saved = record.setdefault("analysis_pages", {})
    if str(offset) in saved and saved[str(offset)]["sha256"] != digest:
        raise ScheduleExecutionError("evidence_scope_changed")
    saved[str(offset)] = {"sha256": digest, "fields": page}
    return result
