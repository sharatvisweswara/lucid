"""One transactional decision writer for reader actions and approved rules."""

import uuid

from sqlalchemy import delete

from hermione.models.knowledge import AssociationDecision, AssociationReview, ConfirmedAssociation


async def record(session, proposal, state, *, action, key, digest, defer_until=None, policy=None):
    """Caller owns validation, current-input checks and ordered document locks."""
    version = (state.version if state else 0) + 1
    decision = AssociationDecision(
        id=uuid.uuid4(),
        proposal_id=proposal.id,
        version=version,
        action=action,
        idempotency_key=key,
        payload_hash=digest,
        defer_until=defer_until,
        origin="rule" if policy is not None else "user",
        policy=policy,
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
            proposal_id=proposal.id,
            decision_id=decision.id,
            version=version,
            status=status,
            defer_until=defer_until,
        )
        session.add(state)
    else:
        state.version, state.status, state.decision_id, state.defer_until = (
            version,
            status,
            decision.id,
            defer_until,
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
                proposal_id=proposal.id,
                decision_id=decision.id,
                left_document_id=proposal.left_document_id,
                right_document_id=proposal.right_document_id,
            )
        )
    if action == "confirm" or withdrawn:
        from hermione.associations.cache import invalidate_answers

        await invalidate_answers(session, [proposal.left_document_id, proposal.right_document_id])
    await session.flush()
    return decision
