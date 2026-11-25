"""Bounded deterministic proposal generation over current effective inputs."""

import uuid

from sqlalchemy import case, func, select, text

from hermione.associations.builders import definitions
from hermione.associations.indexing import enabled
from hermione.config import settings
from hermione.models.knowledge import (
    AssociationObservation,
    AssociationParticipant,
    AssociationProposal,
    Document,
)
from hermione.understanding.corrections import category_condition, contracts
from hermione.understanding.evidence import fingerprint


async def pilot_lock(session):
    # Short deterministic work only; also serializes pair-budget and review versions.
    await session.execute(text("SELECT pg_advisory_xact_lock(734219865019)"))


def applicable_observations():
    eligible = []
    for builder in definitions().values():
        eligible.append(
            (AssociationObservation.builder_id == builder.id)
            & (AssociationObservation.builder_revision == builder.revision)
            & (AssociationObservation.class_contract == contracts()[builder.class_id])
            & category_condition(builder.class_id)
        )
    from sqlalchemy import or_

    return (
        select(AssociationObservation)
        .join(Document)
        .where(
            Document.id.in_(settings.association_pilot_documents),
            AssociationObservation.evidence_generation == Document.evidence_generation,
            or_(*eligible),
        )
    )


async def generate_pair(session, first, second):
    builder = definitions()[first.builder_id]
    comparison = builder.compare(first.payload, second.payload)
    if comparison is None:
        return "no_match"
    left, right = sorted([first, second], key=lambda item: item.logical_key)
    key = fingerprint(
        [builder.predicate, ["left", left.logical_key], ["right", right.logical_key]]
    )
    digest = fingerprint([builder.id, builder.revision, left.input_hash, right.input_hash])
    existing = await session.scalar(
        select(AssociationProposal.id).where(
            AssociationProposal.semantic_key == key,
            AssociationProposal.input_hash == digest,
        )
    )
    if existing:
        return "existing"
    version = (
        await session.scalar(
            select(func.max(AssociationProposal.version)).where(
                AssociationProposal.semantic_key == key
            )
        )
        or 0
    )
    if version == 0:
        count = await session.scalar(
            select(func.count(func.distinct(AssociationProposal.semantic_key)))
        )
        if count >= settings.association_pilot_pair_limit:
            return "pilot_limit"
    proposal = AssociationProposal(
        id=uuid.uuid4(),
        builder_id=builder.id,
        builder_revision=builder.revision,
        predicate=builder.predicate,
        semantic_key=key,
        input_hash=digest,
        version=version + 1,
        left_document_id=left.document_id,
        right_document_id=right.document_id,
        comparison=comparison,
    )
    session.add(proposal)
    await session.flush()
    for role, observation in [("left", left), ("right", right)]:
        session.add(
            AssociationParticipant(
                proposal_id=proposal.id,
                role=role,
                object_id=observation.object_id,
                document_id=observation.document_id,
                logical_key=observation.logical_key,
                input_hash=observation.input_hash,
                payload=observation.payload,
            )
        )
    return "created"


async def generate(session, document_id):
    """One native job's budget; caller commits the cursor with immutable proposals."""
    if not enabled(document_id):
        return {"status": "disabled", "objects": 0, "comparisons": 0, "created": 0}
    await pilot_lock(session)
    # Same order as corrections/publication; no cross-document lock for suggestions.
    doc = await session.get(Document, document_id, with_for_update=True)
    if doc is None:
        return {"status": "missing", "objects": 0, "comparisons": 0, "created": 0}
    rows = (
        await session.scalars(
            applicable_observations()
            .where(
                AssociationObservation.document_id == document_id,
                AssociationObservation.dirty.is_(True),
            )
            .order_by(AssociationObservation.id)
            .limit(settings.association_object_batch)
            .with_for_update(of=AssociationObservation)
        )
    ).all()
    result = {"status": "complete", "objects": len(rows), "comparisons": 0, "created": 0}
    for row in rows:
        candidates = (
            await session.scalars(
                applicable_observations()
                .where(
                    AssociationObservation.builder_id == row.builder_id,
                    AssociationObservation.scope_key == row.scope_key,
                    AssociationObservation.document_id != document_id,
                    AssociationObservation.id > row.candidate_after,
                )
                .order_by(AssociationObservation.id)
                .limit(settings.association_candidate_batch + 1)
            )
        ).all()
        bounded = candidates[: settings.association_candidate_batch]
        coverage = dict(row.coverage)
        coverage["candidate_limit"] = len(candidates) > len(bounded)
        coverage["pilot_limit"] = False
        compared = 0
        for other in bounded:
            status = await generate_pair(session, row, other)
            result["comparisons"] += 1
            compared += 1
            result["created"] += status == "created"
            if status == "pilot_limit":
                coverage["pilot_limit"] = True
                result["status"] = "pilot_limit"
                coverage["pairs_omitted"] = coverage.get("pairs_omitted", 0) + 1
            row.candidate_after = other.id
        row.dirty = bool(coverage["candidate_limit"])
        row.coverage = {
            **coverage,
            "compared": coverage.get("compared", 0) + compared,
            "missing": row.payload.get("missing", []),
        }
    await session.flush()
    result["remaining"] = await session.scalar(
        select(func.count())
        .select_from(AssociationObservation)
        .where(
            AssociationObservation.document_id == document_id,
            AssociationObservation.dirty.is_(True),
        )
    )
    if result["remaining"] and result["status"] == "complete":
        result["status"] = "continuation"
    return result


def latest_proposals():
    # Reverted inputs can make an earlier immutable comparison applicable again.
    # Prefer that version for review, but never restore its factual projection.
    valid_observations = (
        applicable_observations().with_only_columns(AssociationObservation.id).correlate(None)
    )
    matching = (
        select(AssociationParticipant.proposal_id)
        .join(
            AssociationObservation,
            (AssociationObservation.logical_key == AssociationParticipant.logical_key)
            & (AssociationObservation.input_hash == AssociationParticipant.input_hash),
        )
        .where(AssociationObservation.id.in_(valid_observations))
        .group_by(AssociationParticipant.proposal_id)
        .having(func.count() == 2)
        .correlate(None)
    )
    ranked = select(
        AssociationProposal.id,
        func.row_number()
        .over(
            partition_by=AssociationProposal.semantic_key,
            order_by=(
                case((AssociationProposal.id.in_(matching), 1), else_=0).desc(),
                AssociationProposal.version.desc(),
            ),
        )
        .label("position"),
    ).subquery()
    return (
        select(AssociationProposal)
        .join(ranked, ranked.c.id == AssociationProposal.id)
        .where(ranked.c.position == 1)
    )
