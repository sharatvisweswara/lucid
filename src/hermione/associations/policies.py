"""Declarative permissions over validated matches, never source/domain branching."""

import asyncio
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from hermione.associations.builders import definitions
from hermione.associations.registry import normalized
from hermione.understanding.evidence import fingerprint

Scope = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    label: str = Field(min_length=1, max_length=120)
    revision: int = Field(ge=1, le=1000000)
    kind: Literal["exact_scoped_reference"] = "exact_scoped_reference"
    builder_id: str = Field(min_length=1, max_length=80)
    scopes: list[Scope] = Field(min_length=1, max_length=16)
    enabled: bool = True

    @model_validator(mode="after")
    def validate_contract(self):
        if self.builder_id not in definitions() or any(ord(c) < 32 for c in self.label):
            raise ValueError("invalid_policy")
        self.label = self.label.strip()
        self.scopes = sorted({normalized(value) for value in self.scopes})
        if not self.label or not all(self.scopes):
            raise ValueError("invalid_policy")
        return self

    def provenance(self):
        return {
            "id": self.id,
            "label": self.label,
            "revision": self.revision,
            "fingerprint": fingerprint(self.model_dump()),
            "definition": self.model_dump(),
        }


def validate_rules(values):
    if not isinstance(values, list) or len(values) > 16:
        raise ValueError("invalid_policies")
    rules = [Rule.model_validate(value) for value in values]
    if len({rule.id for rule in rules}) != len(rules):
        raise ValueError("duplicate_policy")
    return [rule.model_dump() for rule in rules]


def matching_rule(view, rules):
    comparison = view["comparison"]
    if (
        not view["applicable"]
        or view["status"] not in {"suggested", "needs_review"}
        or comparison["kind"] != "reference"
        or comparison["missing"]
        or comparison["contradictions"]
        or not {"same_supported_scope", "same_supported_reference"}.issubset(comparison["reasons"])
    ):
        return None
    builder = definitions().get(view["builder_id"])
    if builder is None or len(view["participants"]) != 2:
        return None
    people = [person["details"] for person in view["participants"]]
    scopes = [normalized(person.get(builder.scope_field)) for person in people]
    references = [person.get(builder.reference_field) for person in people]
    if (
        not scopes[0]
        or scopes[0] != scopes[1]
        or not references[0]
        or references[0] != references[1]
    ):
        return None
    # Stable order makes overlapping permissions deterministic; there is no score
    # threshold, approximate identity, merchant alias inference or model invocation.
    for rule in sorted(rules, key=lambda item: item.id):
        if rule.enabled and rule.builder_id == builder.id and scopes[0] in rule.scopes:
            return rule
    return None


async def apply_one(proposal_id, rules):
    from sqlalchemy import select

    from hermione.associations.decisions import record
    from hermione.associations.engine import pilot_lock
    from hermione.associations.reads import get
    from hermione.db import async_session
    from hermione.models.knowledge import (
        AssociationDecision,
        AssociationProposal,
        AssociationReview,
        Document,
    )

    async with async_session() as session:
        await pilot_lock(session)
        proposal = await session.get(AssociationProposal, proposal_id)
        if proposal is None:
            return False
        for doc_id in sorted([proposal.left_document_id, proposal.right_document_id]):
            if await session.get(Document, doc_id, with_for_update=True) is None:
                return False
        view = await get(session, proposal.id)
        rule = matching_rule(view, rules)
        if rule is None:
            return False
        # A personal veto survives retries, material versions and policy edits.
        # Restoring a review does not silently grant automatic confirmation.
        veto = await session.scalar(
            select(AssociationDecision.id)
            .join(AssociationProposal, AssociationDecision.proposal_id == AssociationProposal.id)
            .where(
                AssociationProposal.semantic_key == proposal.semantic_key,
                AssociationDecision.origin == "user",
                AssociationDecision.action.in_(["reject", "defer", "revoke", "restore"]),
            )
            .limit(1)
        )
        if veto:
            return False
        state = await session.get(AssociationReview, proposal.id, with_for_update=True)
        policy = rule.provenance()
        digest = fingerprint(
            {
                "proposal_id": str(proposal.id),
                "input_hash": proposal.input_hash,
                "policy": policy,
                "review_version": state.version if state else 0,
            }
        )
        await record(
            session,
            proposal,
            state,
            action="confirm",
            key=uuid.uuid5(uuid.NAMESPACE_URL, "hermione:association-policy:" + digest),
            digest=digest,
            policy=policy,
        )
        await session.commit()
        return True


async def apply_policies(document_id):
    from sqlalchemy import or_

    from hermione.associations.engine import latest_proposals
    from hermione.associations.indexing import enabled
    from hermione.config import settings
    from hermione.db import async_session
    from hermione.models.knowledge import AssociationProposal

    if not enabled(document_id) or not settings.association_policies:
        return 0
    rules = [Rule.model_validate(value) for value in settings.association_policies]
    # The existing pilot bounds the entire semantic-pair population at fifty.
    # Read review candidates directly: UI page limits must not affect decisions.
    async with async_session() as session:
        ids = list(
            await session.scalars(
                latest_proposals()
                .with_only_columns(AssociationProposal.id)
                .where(
                    or_(
                        AssociationProposal.left_document_id == document_id,
                        AssociationProposal.right_document_id == document_id,
                    )
                )
                .order_by(AssociationProposal.id)
                .limit(settings.association_pilot_pair_limit)
            )
        )
    confirmed = 0
    async with asyncio.timeout(10):
        for proposal_id in ids:
            confirmed += await apply_one(proposal_id, rules)
    return confirmed
