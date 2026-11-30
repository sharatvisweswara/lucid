"""One applicability boundary for suggested and explicitly confirmed connections."""

from datetime import UTC, datetime

from sqlalchemy import func, select, tuple_

from lucid.associations.builders import definitions
from lucid.associations.engine import applicable_observations, latest_proposals
from lucid.associations.indexing import enabled
from lucid.config import settings
from lucid.models.knowledge import (
    AssociationDecision,
    AssociationObservation,
    AssociationParticipant,
    AssociationProposal,
    AssociationReview,
    ConfirmedAssociation,
    Document,
    DocumentStatus,
    EvidenceVersion,
)


async def load(session, proposals):
    """Batch all dependency reads; no source text/model calls or history scans per card."""
    ids = [row.id for row in proposals]
    if not ids:
        return []
    participants = (
        await session.scalars(
            select(AssociationParticipant).where(AssociationParticipant.proposal_id.in_(ids))
        )
    ).all()
    keys = {row.logical_key for row in participants}
    current = {
        row.logical_key: row
        for row in (
            await session.scalars(
                applicable_observations().where(AssociationObservation.logical_key.in_(keys))
            )
        ).all()
    }
    reviews = {
        row.proposal_id: row
        for row in (
            await session.scalars(
                select(AssociationReview).where(AssociationReview.proposal_id.in_(ids))
            )
        ).all()
    }
    confirmed = {
        row.proposal_id: row
        for row in (
            await session.scalars(
                select(ConfirmedAssociation)
                .join(
                    AssociationReview,
                    (AssociationReview.proposal_id == ConfirmedAssociation.proposal_id)
                    & (AssociationReview.decision_id == ConfirmedAssociation.decision_id),
                )
                .join(
                    AssociationDecision,
                    (AssociationDecision.id == ConfirmedAssociation.decision_id)
                    & (AssociationDecision.proposal_id == ConfirmedAssociation.proposal_id),
                )
                .where(
                    ConfirmedAssociation.proposal_id.in_(ids),
                    AssociationReview.status == "confirmed",
                    AssociationDecision.action == "confirm",
                )
            )
        ).all()
    }
    decisions = {
        row.id: row
        for row in (
            await session.scalars(
                select(AssociationDecision).where(
                    AssociationDecision.id.in_({value.decision_id for value in confirmed.values()})
                )
            )
        ).all()
    }
    evidence_keys = {
        (row.document_id, row.payload.get("evidence_generation", "")) for row in participants
    }
    evidence = {
        (row.document_id, row.generation): row.payload
        for row in (
            await session.scalars(
                select(EvidenceVersion).where(
                    tuple_(EvidenceVersion.document_id, EvidenceVersion.generation).in_(
                        evidence_keys
                    )
                )
            )
        ).all()
    }
    past = (
        select(
            AssociationProposal.semantic_key,
            AssociationDecision.action,
            AssociationDecision.created_at,
            func.row_number()
            .over(
                partition_by=AssociationProposal.semantic_key,
                order_by=(
                    AssociationDecision.created_at.desc(),
                    AssociationDecision.version.desc(),
                ),
            )
            .label("position"),
        )
        .join(AssociationDecision, AssociationDecision.proposal_id == AssociationProposal.id)
        .where(
            AssociationProposal.semantic_key.in_({row.semantic_key for row in proposals}),
            AssociationProposal.id.not_in(ids),
        )
        .subquery()
    )
    previous = {
        row.semantic_key: {"action": row.action, "at": row.created_at.isoformat()}
        for row in (await session.execute(select(past).where(past.c.position == 1))).all()
    }
    result = []
    now = datetime.now(UTC)
    for proposal in proposals:
        people = sorted(
            (row for row in participants if row.proposal_id == proposal.id),
            key=lambda row: row.role,
        )
        builder = definitions().get(proposal.builder_id)
        valid = (
            enabled()
            and builder is not None
            and builder.revision == proposal.builder_revision
            and len(people) == 2
            and {row.role for row in people} == {"left", "right"}
            and all(
                row.logical_key in current
                and current[row.logical_key].input_hash == row.input_hash
                for row in people
            )
        )
        review = reviews.get(proposal.id)
        status = "suggested" if valid else "needs_review"
        if review and valid:
            status = review.status
            if status == "confirmed" and proposal.id not in confirmed:
                status = "needs_review"
            elif (
                status == "deferred" and review.defer_until and review.defer_until <= now
            ) or status in {"revoked", "restored"}:
                status = "suggested"
        if valid and review is None and proposal.semantic_key in previous:
            status = "needs_review"
        summary = {
            "previous_decision": previous.get(proposal.semantic_key),
            "id": str(proposal.id),
            "builder_id": proposal.builder_id,
            "label": builder.label if builder else "Document connection",
            "predicate": proposal.predicate,
            "version": proposal.version,
            "input_hash": proposal.input_hash,
            "review_version": review.version if review else 0,
            "status": status,
            "applicable": bool(valid),
            "comparison": proposal.comparison,
            "created_at": proposal.created_at.isoformat(),
            "confirmation": {
                "decision_id": str(confirmed[proposal.id].decision_id),
                "origin": decisions[confirmed[proposal.id].decision_id].origin,
                "policy": {
                    key: value
                    for key, value in (
                        decisions[confirmed[proposal.id].decision_id].policy or {}
                    ).items()
                    if key in {"id", "label", "revision", "fingerprint"}
                }
                or None,
            }
            if status == "confirmed"
            else None,
            "defer_until": review.defer_until.isoformat()
            if review and review.defer_until
            else None,
            "participants": [],
        }
        for item in people:
            source = evidence.get((item.document_id, item.payload.get("evidence_generation", "")))
            summary["participants"].append(
                {
                    "role": item.role,
                    "document_id": str(item.document_id),
                    "object_revision_id": str(item.object_id),
                    "object_key": item.logical_key,
                    "source_title": item.payload["source_title"][:500],
                    "details": bounded_details(
                        item.payload.get("details", {}),
                        (builder.scope_field, builder.reference_field) if builder else (),
                    ),
                    "detail_limits": {
                        key: {"shown": min(10, len(value)), "total": len(value)}
                        for key, value in item.payload.get("details", {}).items()
                        if isinstance(value, list) and len(value) > 10
                    },
                    "event": item.payload.get("event", {}),
                    "observed_at": item.payload.get("observed_at"),
                    "passages": passages(source, item.payload.get("support", {})),
                    "saved_fields": sorted(item.payload.get("field_origins", {})),
                }
            )
        result.append(summary)
    return result


def bounded_details(values, full_fields=()):
    def clipped(value, full=False):
        if not isinstance(value, str):
            return None
        return value if full or len(value) <= 240 else value[:240] + "…"

    return {
        key: [
            {field: clipped(content) for field, content in child.items()} for child in value[:10]
        ]
        if isinstance(value, list)
        else clipped(value, key in full_fields)
        for key, value in values.items()
    }


def passages(source, support):
    if not source:
        return []
    result, seen = [], set()
    for field, anchors in support.items():
        for anchor in anchors[:1]:
            key = (
                anchor.get("part_id"),
                anchor.get("pointer"),
                anchor.get("start"),
                anchor.get("end"),
            )
            if key in seen:
                continue
            seen.add(key)
            if anchor.get("part_id"):
                text = next(
                    (
                        part["text"]
                        for part in source.get("parts", [])
                        if part["id"] == anchor["part_id"]
                    ),
                    "",
                )
            elif anchor["pointer"].startswith("/structured/"):
                name = (
                    anchor["pointer"][len("/structured/") :].replace("~1", "/").replace("~0", "~")
                )
                text = str(source.get("structured", {}).get(name, ""))
            else:
                text = source.get("title", "")
            start, end = anchor.get("start", 0), anchor.get("end", len(text))
            excerpt = text[max(0, start - 80) : min(len(text), end + 100)][:400]
            result.append({"field": field, "text": excerpt, "anchor": anchor})
            if len(result) == 8:
                return result
    return result


async def get(session, proposal_id):
    proposal = await session.get(AssociationProposal, proposal_id)
    rows = await load(session, [proposal]) if proposal else []
    return rows[0] if rows else None


async def list_connections(
    session, *, document_id=None, confirmed_only=False, after=None, limit=50, state="open"
):
    if not enabled():
        return {"enabled": False, "items": [], "cursor": None}
    stmt = latest_proposals()
    if confirmed_only:
        ready = select(Document.id).where(Document.status == DocumentStatus.ready)
        stmt = stmt.where(
            AssociationProposal.left_document_id.in_(ready),
            AssociationProposal.right_document_id.in_(ready),
        )
    if document_id:
        stmt = stmt.where(
            (AssociationProposal.left_document_id == document_id)
            | (AssociationProposal.right_document_id == document_id)
        )
    if after:
        # Immutable UUID keyset; ordering has no claimed event-time meaning.
        stmt = stmt.where(AssociationProposal.id > after)
    # Fifty unique pairs is a global pilot bound; filter after shared applicability.
    proposals = (await session.scalars(stmt.order_by(AssociationProposal.id).limit(51))).all()
    views = await load(session, proposals)
    if confirmed_only or state == "confirmed":
        views = [row for row in views if row["status"] == "confirmed"]
    elif state in {"rejected", "deferred"}:
        views = [row for row in views if row["status"] == state]
    elif state == "open":
        views = [row for row in views if row["status"] not in {"rejected", "deferred"}]
    visible, counts, visible_limit = [], {}, False
    for row in views:
        keys = [item["object_key"] for item in row["participants"]]
        if any(counts.get(key, 0) >= settings.association_visible_per_object for key in keys):
            visible_limit = True
            break
        visible.append(row)
        for key in keys:
            counts[key] = counts.get(key, 0) + 1
    bounded = visible[: max(1, min(limit, 50))]
    return {
        "enabled": True,
        "items": bounded,
        "cursor": bounded[-1]["id"] if len(views) > len(bounded) else None,
        "pilot_pair_limit": settings.association_pilot_pair_limit,
        "visible_limit": visible_limit,
    }


async def confirmed_for_documents(session, document_ids, *, both=True):
    if not enabled() or not document_ids:
        return []
    ready = select(Document.id).where(Document.status == DocumentStatus.ready)
    left = AssociationProposal.left_document_id.in_(document_ids)
    right = AssociationProposal.right_document_id.in_(document_ids)
    proposals = (
        await session.scalars(
            select(AssociationProposal)
            .join(ConfirmedAssociation, ConfirmedAssociation.proposal_id == AssociationProposal.id)
            .where(
                (left & right) if both else (left | right),
                AssociationProposal.left_document_id.in_(ready),
                AssociationProposal.right_document_id.in_(ready),
            )
            .limit(50)
        )
    ).all()
    return [row for row in await load(session, proposals) if row["status"] == "confirmed"]
