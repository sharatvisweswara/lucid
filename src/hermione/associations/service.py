"""Version-checked human decisions; only confirmation writes the factual projection."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select

from hermione.associations.engine import pilot_lock
from hermione.associations.indexing import enabled, synchronize
from hermione.associations.queue import enqueue
from hermione.associations.reads import get, list_connections
from hermione.db import async_session
from hermione.models.knowledge import (
    AssociationCoverage,
    AssociationDecision,
    AssociationObservation,
    AssociationProposal,
    AssociationReview,
    ConfirmedAssociation,
    Document,
)
from hermione.understanding.corrections import effective
from hermione.understanding.evidence import fingerprint


class ReviewError(ValueError):
    pass


async def review(proposal_id, request):
    if (
        not isinstance(request, dict)
        or set(request)
        - {"action", "input_hash", "review_version", "idempotency_key", "defer_until"}
        or not isinstance(request.get("action"), str)
    ):
        raise ReviewError("invalid_review")
    action = request["action"]
    if action not in {"confirm", "reject", "defer", "revoke", "restore"}:
        raise ReviewError("invalid_review")
    try:
        if not isinstance(request.get("idempotency_key"), str):
            raise ValueError()
        key = uuid.UUID(request["idempotency_key"])
    except (ValueError, TypeError):
        raise ReviewError("invalid_review") from None
    digest = fingerprint({"proposal_id": str(proposal_id), **request})
    until = None
    if action == "defer":
        try:
            until = datetime.fromisoformat(request["defer_until"])
            if until.utcoffset() is None:
                raise ValueError()
        except (KeyError, ValueError, TypeError):
            raise ReviewError("invalid_review_date") from None
    async with async_session() as session:
        await pilot_lock(session)
        prior = await session.scalar(
            select(AssociationDecision).where(AssociationDecision.idempotency_key == key)
        )
        if prior:
            if prior.payload_hash != digest:
                raise ReviewError("idempotency_conflict")
            return {**(await get(session, proposal_id)), "replayed": True}
        if until and until <= datetime.now(UTC):
            raise ReviewError("invalid_review_date")
        proposal = await session.get(AssociationProposal, proposal_id)
        if proposal is None:
            return None
        # Serialize with either document's correction/publication/deletion.
        for doc_id in sorted([proposal.left_document_id, proposal.right_document_id]):
            if await session.get(Document, doc_id, with_for_update=True) is None:
                raise ReviewError("inputs_changed")
        state = await session.get(AssociationReview, proposal_id, with_for_update=True)
        view = await get(session, proposal_id)
        if (
            type(request.get("review_version")) is not int
            or request["review_version"] != (state.version if state else 0)
            or request.get("input_hash") != proposal.input_hash
        ):
            raise ReviewError("review_conflict")
        if action != "revoke" and not enabled():
            raise ReviewError("disabled")
        if action != "revoke" and not view["applicable"]:
            raise ReviewError("inputs_changed")
        if action == "revoke":
            confirmed = await session.scalar(
                select(ConfirmedAssociation.proposal_id).where(
                    ConfirmedAssociation.proposal_id == proposal_id
                )
            )
            if confirmed is None:
                raise ReviewError("not_confirmed")
        if action == "restore" and (state is None or state.status not in {"rejected", "deferred"}):
            raise ReviewError("nothing_to_restore")
        version = (state.version if state else 0) + 1
        decision = AssociationDecision(
            id=uuid.uuid4(),
            proposal_id=proposal_id,
            version=version,
            action=action,
            idempotency_key=key,
            payload_hash=digest,
            defer_until=until,
        )
        session.add(decision)
        await session.flush()
        status = {
            "confirm": "confirmed",
            "reject": "rejected",
            "defer": "deferred",
            "revoke": "revoked",
            "restore": "restored",
        }[action]
        if state is None:
            state = AssociationReview(
                proposal_id=proposal_id,
                decision_id=decision.id,
                version=version,
                status=status,
                defer_until=until,
            )
            session.add(state)
        else:
            state.version, state.status, state.decision_id, state.defer_until = (
                version,
                status,
                decision.id,
                until,
            )
        withdrawn = (
            await session.execute(
                delete(ConfirmedAssociation)
                .where(ConfirmedAssociation.semantic_key == proposal.semantic_key)
                .returning(ConfirmedAssociation.proposal_id)
            )
        ).all()
        if action == "confirm":
            session.add(
                ConfirmedAssociation(
                    semantic_key=proposal.semantic_key,
                    proposal_id=proposal_id,
                    decision_id=decision.id,
                    left_document_id=proposal.left_document_id,
                    right_document_id=proposal.right_document_id,
                )
            )
        if action == "confirm" or withdrawn:
            from hermione.associations.cache import invalidate_answers

            await invalidate_answers(
                session, [proposal.left_document_id, proposal.right_document_id]
            )
        await session.flush()
        result = await get(session, proposal_id)
        await session.commit()
        return result


async def document_connections(document_id, *, after=None, limit=50):
    async with async_session() as session:
        if await session.get(Document, document_id) is None:
            return None
        result = await list_connections(session, document_id=document_id, after=after, limit=limit)
        rows = (
            await session.scalars(
                select(AssociationObservation).where(
                    AssociationObservation.document_id == document_id
                )
            )
        ).all()
        result["in_cohort"] = enabled(document_id)
        saved_coverage = await session.get(AssociationCoverage, document_id)
        result["coverage"] = {
            **(saved_coverage.report if saved_coverage else {}),
            "indexed_objects": len(rows),
            "pending": sum(
                row.dirty and not row.coverage.get("pilot_limit", False) for row in rows
            ),
            "held": sum(row.dirty and row.coverage.get("pilot_limit", False) for row in rows),
            "candidate_limit": any(row.coverage.get("candidate_limit") for row in rows),
            "pilot_limit": any(row.coverage.get("pilot_limit") for row in rows),
            "missing": sorted({key for row in rows for key in row.payload.get("missing", [])}),
        }
        return result


async def request_refresh(document_id):
    if not enabled(document_id):
        raise ReviewError("outside_cohort")
    from hermione.understanding.service import get_understanding

    if await get_understanding(document_id) is None:
        return None
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            return None
        view = await effective(session, doc)
        if view is None or view["report"].get("classification", {}).get("status") not in {
            "succeeded",
            "partial",
        }:
            raise ReviewError("analysis_needed")
        await synchronize(session, doc, view)
        queued = await enqueue(session, doc.id)
        await session.commit()
        return {"queued": queued}
