"""Transactional current-input projection and immediate factual withdrawal."""

import uuid
from collections import Counter

from sqlalchemy import delete, select

from hermione.associations.builders import definitions
from hermione.config import settings
from hermione.models.knowledge import (
    AssociationCoverage,
    AssociationObservation,
    AssociationParticipant,
    ConfirmedAssociation,
    Document,
    EvidenceVersion,
)
from hermione.understanding.corrections import category_condition, contracts
from hermione.understanding.evidence import fingerprint


def enabled(document_id=None):
    return (
        settings.associations_enabled
        and bool(settings.association_pilot_documents)
        and (document_id is None or document_id in settings.association_pilot_documents)
    )


async def withdraw(session, keys):
    if keys:
        affected = select(AssociationParticipant.proposal_id).where(
            AssociationParticipant.logical_key.in_(keys)
        )
        removed = (
            await session.execute(
                delete(ConfirmedAssociation)
                .where(ConfirmedAssociation.proposal_id.in_(affected))
                .returning(
                    ConfirmedAssociation.left_document_id, ConfirmedAssociation.right_document_id
                )
            )
        ).all()
        from hermione.associations.cache import invalidate_answers

        await invalidate_answers(session, [key for pair in removed for key in pair])


async def invalidate_document(session, document_id):
    coverage = await session.get(AssociationCoverage, document_id)
    if coverage:
        coverage.report = {"status": "needs_analysis", "objects": 0, "indexed": 0}
    rows = (
        await session.scalars(
            select(AssociationObservation).where(AssociationObservation.document_id == document_id)
        )
    ).all()
    await withdraw(session, [row.logical_key for row in rows])
    await session.execute(
        delete(AssociationObservation).where(AssociationObservation.document_id == document_id)
    )


async def synchronize(session, doc, view):
    """Called inside the same publication transaction as corrections/source changes."""
    previous = {
        row.logical_key: row
        for row in (
            await session.scalars(
                select(AssociationObservation).where(AssociationObservation.document_id == doc.id)
            )
        ).all()
    }
    if not enabled(doc.id):
        if previous:
            await invalidate_document(session, doc.id)
        return False
    changed, keep = False, set()
    coverage = await session.get(AssociationCoverage, doc.id)
    if coverage is None:
        coverage = AssociationCoverage(document_id=doc.id, report={})
        session.add(coverage)
    counts = {
        "status": "current"
        if view["report"].get("classification", {}).get("status") in {"succeeded", "partial"}
        else "needs_analysis",
        "objects": 0,
        "indexed": 0,
        "missing_scope": 0,
        "ambiguous_identity": 0,
        "stale_classes": 0,
    }
    source_title = (
        await session.scalar(
            select(EvidenceVersion.payload["title"].astext).where(
                EvidenceVersion.document_id == doc.id,
                EvidenceVersion.generation == doc.evidence_generation,
            )
        )
        or "Untitled source"
    )
    for builder in definitions().values():
        eligible = await session.scalar(
            select(category_condition(builder.class_id))
            .select_from(Document)
            .where(Document.id == doc.id)
        )
        # Flush the category projection written earlier in this transaction.
        if builder.class_id not in view["report"].get("selected_classes", []):
            continue
        if not eligible:
            counts["stale_classes"] += 1
            continue
        rows = view["report"].get("extraction", {}).get(builder.class_id, {}).get("objects", [])
        counts["objects"] += len(rows)
        observations = [(row, builder.observation(row)) for row in rows]
        for row, value in observations:
            if not value["features"]["reference"]:
                previous_object = next(
                    (
                        old
                        for old in previous.values()
                        if old.builder_id == builder.id
                        and str(old.object_id) == row["object_id"]
                        and old.evidence_generation == doc.evidence_generation
                        and old.payload["features"]["scope"] == value["features"]["scope"]
                    ),
                    None,
                )
                if previous_object:
                    # This is the same explicit immutable object target, not an
                    # array-index guess about a different model revision.
                    value["identity_key"] = previous_object.payload["identity_key"]
        duplicates = Counter(value["identity_key"] for _, value in observations)
        for row, value in observations:
            identity = value["identity_key"]
            if not identity:
                counts["missing_scope"] += 1
                continue
            if duplicates[identity] != 1:
                counts["ambiguous_identity"] += 1
                continue
            counts["indexed"] += 1
            logical = fingerprint([str(doc.id), builder.id, identity])
            keep.add(logical)
            material = {
                "builder_revision": builder.revision,
                "source": doc.evidence_generation,
                "contract": contracts()[builder.class_id],
                "features": value["features"],
                "details": value["details"],
                "support": value["support"],
                "field_origins": value["field_origins"],
            }
            digest = fingerprint(material)
            old = previous.get(logical)
            input_changed = old is None or old.input_hash != digest
            if old is not None and input_changed:
                await withdraw(session, [logical])
            data = dict(
                object_id=uuid.UUID(row["object_id"]),
                document_id=doc.id,
                builder_id=builder.id,
                builder_revision=builder.revision,
                class_id=builder.class_id,
                class_contract=contracts()[builder.class_id],
                evidence_generation=doc.evidence_generation,
                logical_key=logical,
                scope_key=fingerprint(value["features"]["scope"]),
                input_hash=digest,
                payload={
                    **value,
                    "event": builder.event(value),
                    "source_title": source_title,
                    "evidence_generation": doc.evidence_generation,
                    "observed_at": doc.created_at.isoformat(),
                },
            )
            if old:
                for key, item in data.items():
                    setattr(old, key, item)
            else:
                old = AssociationObservation(**data, candidate_after=0, dirty=True, coverage={})
                session.add(old)
                changed = True
            # Compare against the immutable digest captured before assignments.
            if input_changed:
                old.candidate_after, old.dirty, old.coverage = 0, True, {}
                changed = True
    removed = set(previous) - keep
    await withdraw(session, removed)
    if removed:
        await session.execute(
            delete(AssociationObservation).where(AssociationObservation.logical_key.in_(removed))
        )
    coverage.report = counts
    await session.flush()
    return changed
