"""Immutable interpretations and append-only, source-scoped user corrections.

All writes run under the caller's document lock. No model or provider is called.
"""

import json
import uuid
from collections import Counter
from contextlib import suppress
from copy import deepcopy
from dataclasses import asdict

from sqlalchemy import delete, select

from hermione.models.knowledge import (
    CorrectionDecision,
    CorrectionOperation,
    Document,
    DocumentEntity,
    EffectiveCategory,
    Summary,
    UnderstandingObjectRevision,
    UnderstandingRevision,
    UnderstandingState,
)
from hermione.understanding.evidence import fingerprint
from hermione.understanding.registry import definitions
from hermione.understanding.validation import annotate, objects

NAMES = "@names"


class CorrectionError(ValueError):
    pass


def contracts():
    from hermione.understanding.entities import KINDS, ROLES

    result = {
        key: fingerprint(
            {
                k: v
                for k, v in asdict(spec).items()
                if k
                in {
                    "id",
                    "definition",
                    "fields",
                    "children",
                    "child_fields",
                    "identity",
                    "revision",
                    "validator",
                }
            }
        )
        for key, spec in definitions().items()
    }
    result[NAMES] = fingerprint({"types": KINDS, "roles": ROLES, "version": 1})
    return result


def descriptors():
    return [
        {
            "id": spec.id,
            "fields": list(spec.fields),
            "children": spec.children,
            "child_fields": list(spec.child_fields),
        }
        for spec in definitions().values()
    ]


def collection(report, class_id):
    if class_id == NAMES:
        return report.setdefault("entities", {}).setdefault("mentions", [])
    return (
        report.setdefault("extraction", {})
        .setdefault(class_id, {"status": "not_requested", "objects": []})
        .setdefault("objects", [])
    )


def source_key(row, class_id):
    if class_id == NAMES:
        return fingerprint([row["name"], row["source_span"]]) if row.get("source_span") else None
    spec = definitions()[class_id]
    values = row["values"]
    # Literal identity support is necessary for equivalence, but is not a factual link.
    if all(values.get(key) and row.get("support", {}).get(key) for key in spec.identity):
        return fingerprint([[key, values[key], row["support"][key]] for key in spec.identity])
    return None


async def snapshot(session, doc, report, *, lineage=None):
    """Idempotent immutable snapshot of model data, excluding the separate summary."""
    payload = deepcopy(report)
    for key in ("summary", "status", "code", "effective", "corrections"):
        payload.pop(key, None)
    payload.get("stage_generations", {}).pop("summary", None)
    digest = fingerprint({"source": doc.evidence_generation, "report": payload})
    identifier = uuid.uuid5(doc.id, digest)
    revision = await session.get(UnderstandingRevision, identifier)
    if revision is None:
        revision = UnderstandingRevision(
            id=identifier,
            document_id=doc.id,
            evidence_generation=doc.evidence_generation,
            payload_hash=digest,
            report={},
            contracts=contracts(),
            lineage=lineage or {},
        )
        session.add(revision)
        await session.flush()
        for class_id in [*payload.get("extraction", {}), NAMES]:
            rows = collection(payload, class_id)
            keys = [source_key(row, class_id) for row in rows]
            counts = Counter(keys)
            for index, row in enumerate(rows):
                row["object_id"] = str(uuid.uuid5(identifier, f"{class_id}:{index}"))
                key = keys[index] if keys[index] and counts[keys[index]] == 1 else None
                row["source_key"] = key
                session.add(
                    UnderstandingObjectRevision(
                        id=uuid.UUID(row["object_id"]),
                        revision_id=identifier,
                        class_id=class_id,
                        source_key=key,
                        origin="model",
                        payload=deepcopy(row),
                    )
                )
        revision.report = payload
    state = await session.get(UnderstandingState, doc.id)
    if state is None:
        state = UnderstandingState(
            document_id=doc.id, revision_id=identifier, correction_version=0, summary_stale=False
        )
        session.add(state)
    else:
        if state.revision_id != identifier:
            state.summary_stale = True
            from sqlalchemy import update

            await session.execute(
                update(Summary).where(Summary.document_id == doc.id).values(is_current=False)
            )
        state.revision_id = identifier
    await session.flush()
    return revision, state


async def history(session, document_id):
    decisions = (
        await session.scalars(
            select(CorrectionDecision)
            .where(CorrectionDecision.document_id == document_id)
            .order_by(CorrectionDecision.version)
        )
    ).all()
    operations = (
        await session.scalars(
            select(CorrectionOperation)
            .join(CorrectionDecision)
            .where(CorrectionDecision.document_id == document_id)
            .order_by(CorrectionDecision.version, CorrectionOperation.position)
        )
    ).all()
    return decisions, operations


async def effective(session, doc, revision=None):
    state = await session.get(UnderstandingState, doc.id)
    if state is None:
        return None
    revision = revision or await session.get(UnderstandingRevision, state.revision_id)
    report = deepcopy(revision.report)
    decisions, operations = await history(session, doc.id)
    revoked = {item.undo_id for item in decisions if item.undo_id}
    active = {item.id: item for item in decisions if not item.undo_id and item.id not in revoked}
    current_contracts = contracts()
    bases = {revision.id: revision}
    applicable, review = [], []
    for operation in operations:
        decision = active.get(operation.decision_id)
        if decision is None:
            continue
        if decision.revision_id not in bases:
            bases[decision.revision_id] = await session.get(
                UnderstandingRevision, decision.revision_id
            )
        base = bases[decision.revision_id]
        # Category edits contain per-class changes, so an unrelated class change is harmless.
        compatible = base.evidence_generation == doc.evidence_generation and (
            all(base.contracts.get(key) == current_contracts.get(key) for key in operation.payload)
            if operation.kind == "categories"
            else base.contracts.get(operation.class_id)
            == current_contracts.get(operation.class_id)
        )
        if compatible:
            applicable.append((decision, operation, base))
        else:
            review.append(str(decision.id))
    selected = set(report.get("selected_classes", []))
    category_origins = {}
    for _, operation, _ in applicable:
        if operation.kind == "categories":
            for key, value in operation.payload.items():
                selected.add(key) if value else selected.discard(key)
                category_origins[key] = "user"
    report["selected_classes"] = sorted(selected)
    report["category_origins"] = category_origins
    pending = []
    for class_id in [*definitions(), NAMES]:
        edits = [
            entry
            for entry in applicable
            if entry[1].class_id == class_id and entry[1].kind != "categories"
        ]
        if not edits:
            continue
        latest = collection(report, class_id)
        by_key = {row["source_key"]: row for row in latest if row.get("source_key")}
        key_counts = Counter(row.get("source_key") for row in latest)
        target_ids = {op.target_id for _, op, _ in edits if op.target_id and op.kind != "add"}
        targets = (
            {
                row.id: row
                for row in (
                    await session.scalars(
                        select(UnderstandingObjectRevision).where(
                            UnderstandingObjectRevision.id.in_(target_ids)
                        )
                    )
                ).all()
            }
            if target_ids
            else {}
        )
        mapping = {}
        safe = True
        for target in targets.values():
            if target.origin == "user" or target.revision_id == revision.id:
                mapping[str(target.id)] = str(target.id)
            elif target.source_key and key_counts[target.source_key] == 1:
                mapping[str(target.id)] = by_key[target.source_key]["object_id"]
            else:
                safe = False
        if not safe:
            # Preserve the edited immutable view, never transplant an edit by array index.
            latest = deepcopy(collection(deepcopy(edits[0][2].report), class_id))
            baseline_keys = Counter(row.get("source_key") for row in latest)
            for target in targets.values():
                row = next((item for item in latest if item["object_id"] == str(target.id)), None)
                if row is None and target.source_key and baseline_keys[target.source_key] == 1:
                    row = next(
                        item for item in latest if item.get("source_key") == target.source_key
                    )
                if row is None and target.origin == "model":
                    # An explicitly edited object introduced by a later immutable revision
                    # must also survive. Its own frozen payload supplies the basis.
                    row = deepcopy(target.payload)
                    latest.append(row)
                mapping[str(target.id)] = row["object_id"] if row else str(target.id)
            pending.append(class_id)
        for _, operation, _ in edits:
            target_id = mapping.get(str(operation.target_id), str(operation.target_id))
            if operation.kind == "add":
                row = deepcopy(operation.payload)
                if not any(item["object_id"] == row["object_id"] for item in latest):
                    latest.append(row)
            elif operation.kind == "remove":
                latest[:] = [row for row in latest if row["object_id"] != target_id]
            else:
                row = next((row for row in latest if row["object_id"] == target_id), None)
                if row is not None:
                    if class_id == NAMES:
                        row.update(deepcopy(operation.payload))
                    else:
                        changed = operation.payload["values"]
                        for key in list(row.get("support", {})):
                            if any(key == name or key.startswith(name + "/") for name in changed):
                                row["support"].pop(key)
                        for key in list(row.get("field_validation", {})):
                            if any(key == name or key.startswith(name + "/") for name in changed):
                                row["field_validation"].pop(key)
                        row["values"].update(deepcopy(changed))
                        row.setdefault("support", {}).update(
                            deepcopy(operation.payload["support"])
                        )
                        row.setdefault("field_origins", {}).update(
                            operation.payload["field_origins"]
                        )
                        for key in changed:
                            row.get("excluded_fields", {}).pop(key, None)
                        spec = definitions()[class_id]
                        row["missing_identity"] = [
                            key for key in spec.identity if not row["values"].get(key)
                        ]
                        row["unsupported_fields"] = [
                            key for key, value in row["support"].items() if not value
                        ]
                    row["origin"] = "user_assertion"
        collection(report, class_id)[:] = latest
    if revision.evidence_generation != doc.evidence_generation:
        report = {
            "selected_classes": [],
            "extraction": {},
            "classification": {"labels": {}},
            "entities": {
                "status": "not_requested",
                "mentions": [],
                "rejected": [],
                "coverage": {"complete": False},
            },
        }
    contexts = (
        await session.scalars(
            select(DocumentEntity.context).where(DocumentEntity.document_id == doc.id)
        )
    ).all()
    identities = {}
    for context in contexts:
        try:
            for mention in json.loads(context or "{}").get("mentions", []):
                identities[(mention["name"], mention["type"])] = mention.get("identity", {})
        except (ValueError, KeyError, TypeError):
            continue
    for mention in report.get("entities", {}).get("mentions", []):
        mention["identity"] = identities.get(
            (mention["name"], mention["type"]), {"status": "unresolved"}
        )
    report["has_user_edits"] = bool(applicable)
    report["effective"] = True
    return {
        "report": report,
        "interpretation_id": str(revision.id),
        "correction_version": state.correction_version,
        "summary_stale": state.summary_stale,
        "new_analysis_available": pending,
        "needs_review": sorted(set(review)),
        "classes": descriptors(),
        "edits": [
            {
                "id": str(item.id),
                "version": item.version,
                "created_at": item.created_at.isoformat(),
                "undone": item.id in revoked,
                "undo_id": str(item.undo_id) if item.undo_id else None,
                "classes": sorted({op.class_id for op in operations if op.decision_id == item.id}),
                "changes": [
                    {
                        "kind": op.kind,
                        "class_id": op.class_id,
                        "values": op.payload.get("values", op.payload),
                        "original": op.before_values,
                    }
                    for op in operations
                    if op.decision_id == item.id
                ],
            }
            for item in decisions
        ],
    }


def validated_values(values, class_id, *, partial):
    spec = definitions().get(class_id)
    if spec is None or not spec.extractable or not isinstance(values, dict):
        raise CorrectionError("invalid_fields")
    allowed = set(spec.fields) | ({spec.children} if spec.children else set())
    if not values or set(values) - allowed:
        raise CorrectionError("invalid_fields")
    complete = {key: None for key in spec.fields}
    if spec.children:
        complete[spec.children] = []
    complete.update(values)
    complete["evidence"] = None
    try:
        parsed = objects({class_id: [complete]}, spec)[0]
    except (ValueError, TypeError, KeyError):
        raise CorrectionError("invalid_fields") from None
    if not partial and not any(parsed.get(key) for key in allowed):
        raise CorrectionError("empty_item")
    return {key: parsed[key] for key in (values if partial else allowed)}


def edited_row(values, class_id, envelope):
    spec = definitions()[class_id]
    complete = {key: values.get(key) for key in spec.fields}
    if spec.children:
        complete[spec.children] = values.get(spec.children, [])
    complete["evidence"] = None
    row = annotate([complete], spec, envelope)[0]
    row.update(origin="user_assertion", field_origins={key: "user" for key in values})
    return row


def edited_mention(values, envelope):
    from hermione.understanding.entities import KINDS, ROLES
    from hermione.understanding.validation import anchors

    if not isinstance(values, dict) or set(values) != {"name", "type", "role"}:
        raise CorrectionError("invalid_name")
    if (
        not isinstance(values["name"], str)
        or not values["name"].strip()
        or len(values["name"]) > 240
        or values["type"] not in KINDS
        or values["role"] not in [None, *ROLES]
    ):
        raise CorrectionError("invalid_name")
    if values["type"] in {"location", "product", "project", "event"} and values["role"] in {
        "merchant",
        "provider",
        "traveler",
        "purchaser",
        "sender",
        "recipient",
        "author",
        "publisher",
    }:
        raise CorrectionError("invalid_name_role")
    return {
        **values,
        "origin": "user_assertion",
        "evidence": None,
        "source_span": None,
        "support": anchors(values["name"], envelope),
    }


async def save(session, doc, envelope, request):
    """Validate the entire edit before appending. Caller locks doc, then commits."""
    if set(request) - {
        "interpretation_id",
        "correction_version",
        "idempotency_key",
        "operations",
        "undo_id",
        "extract_added",
    }:
        raise CorrectionError("invalid_request")
    state = await session.get(UnderstandingState, doc.id)
    digest = fingerprint(request)
    try:
        if not isinstance(request.get("idempotency_key"), str):
            raise ValueError()
        key = uuid.UUID(request["idempotency_key"])
    except (KeyError, ValueError, TypeError):
        raise CorrectionError("invalid_request") from None
    existing = await session.scalar(
        select(CorrectionDecision).where(
            CorrectionDecision.document_id == doc.id, CorrectionDecision.idempotency_key == key
        )
    )
    if existing:
        if existing.payload_hash != digest:
            raise CorrectionError("idempotency_conflict")
        return {**(await effective(session, doc)), "replayed": True}
    if (
        state is None
        or request.get("interpretation_id") != str(state.revision_id)
        or type(request.get("correction_version")) is not int
        or request["correction_version"] != state.correction_version
    ):
        raise CorrectionError("edit_conflict")
    revision = await session.get(UnderstandingRevision, state.revision_id)
    if revision.evidence_generation != doc.evidence_generation:
        raise CorrectionError("source_changed")
    current = await effective(session, doc)
    operations = request.get("operations", [])
    undo = request.get("undo_id")
    if (
        not isinstance(operations, list)
        or len(operations) > 64
        or (bool(undo) == bool(operations))
        or len(str(request)) > 200_000
    ):
        raise CorrectionError("invalid_request")
    decision_id = uuid.uuid4()
    prepared = []
    if undo:
        try:
            if not isinstance(undo, str):
                raise ValueError()
            target = await session.get(CorrectionDecision, uuid.UUID(undo))
        except (ValueError, TypeError):
            target = None
        if (
            target is None
            or target.document_id != doc.id
            or target.undo_id
            or any(edit["undo_id"] == undo for edit in current["edits"])
        ):
            raise CorrectionError("invalid_undo")
    classes = set()
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict) or set(operation) - {
            "kind",
            "class_id",
            "target_id",
            "values",
        }:
            raise CorrectionError("invalid_operation")
        kind, class_id = operation.get("kind"), operation.get("class_id")
        if not isinstance(kind, str) or not isinstance(class_id, str):
            raise CorrectionError("invalid_operation")
        if kind == "categories":
            values = operation.get("values")
            if (
                class_id != "@categories"
                or not isinstance(values, dict)
                or not values
                or set(values) - set(definitions())
                or any(type(v) is not bool for v in values.values())
            ):
                raise CorrectionError("invalid_categories")
            prepared.append(
                (
                    kind,
                    class_id,
                    None,
                    values,
                    {key: key in current["report"]["selected_classes"] for key in values},
                )
            )
            continue
        if kind not in {"add", "set", "remove"} or class_id not in [*definitions(), NAMES]:
            raise CorrectionError("invalid_operation")
        classes.add(class_id)
        target = None
        prior = None
        if kind != "add":
            with suppress(ValueError, TypeError):
                if not isinstance(operation.get("target_id"), str):
                    raise ValueError()
                target = await session.get(
                    UnderstandingObjectRevision, uuid.UUID(operation.get("target_id", ""))
                )
            rows = collection(current["report"], class_id)
            if (
                target is None
                or target.class_id != class_id
                or not any(row["object_id"] == str(target.id) for row in rows)
            ):
                raise CorrectionError("invalid_target")
            old_row = next(row for row in rows if row["object_id"] == str(target.id))
            prior = deepcopy(
                old_row.get("values", {key: old_row.get(key) for key in ("name", "type", "role")})
            )
            owner = await session.get(UnderstandingRevision, target.revision_id)
            if owner.document_id != doc.id:
                raise CorrectionError("invalid_target")
        if kind == "remove":
            payload = {}
        else:
            if class_id == NAMES:
                payload = edited_mention(operation.get("values"), envelope)
            else:
                if class_id not in current["report"]["selected_classes"]:
                    raise CorrectionError("category_not_selected")
                values = validated_values(operation.get("values"), class_id, partial=kind == "set")
                row = edited_row(values, class_id, envelope)
                payload = (
                    row
                    if kind == "add"
                    else {
                        "values": values,
                        "support": {
                            key: value
                            for key, value in row["support"].items()
                            if any(key == name or key.startswith(name + "/") for name in values)
                        },
                        "field_origins": row["field_origins"],
                    }
                )
            if kind == "add":
                identifier = uuid.uuid5(decision_id, str(index))
                payload.update(object_id=str(identifier), source_key=None)
                target = UnderstandingObjectRevision(
                    id=identifier,
                    revision_id=revision.id,
                    class_id=class_id,
                    source_key=None,
                    origin="user",
                    payload=payload,
                )
                session.add(target)
        prepared.append((kind, class_id, target.id if target else None, payload, prior))
    if len(classes) > 1 or (classes and any(item[0] == "categories" for item in prepared)):
        raise CorrectionError("one_group_per_edit")
    state.correction_version += 1
    state.summary_stale = True
    from sqlalchemy import update

    await session.execute(
        update(Summary).where(Summary.document_id == doc.id).values(is_current=False)
    )
    session.add(
        CorrectionDecision(
            id=decision_id,
            document_id=doc.id,
            revision_id=revision.id,
            version=state.correction_version,
            idempotency_key=key,
            payload_hash=digest,
            undo_id=uuid.UUID(undo) if undo else None,
        )
    )
    await session.flush()
    for index, (kind, class_id, target_id, payload, prior) in enumerate(prepared):
        session.add(
            CorrectionOperation(
                id=uuid.uuid4(),
                decision_id=decision_id,
                target_id=target_id,
                before_values=prior,
                position=index,
                class_id=class_id,
                kind=kind,
                payload=payload,
            )
        )
    await session.flush()
    result = await effective(session, doc)
    await project(session, doc, result)
    return result


async def project_categories(session, doc, result):
    await session.execute(delete(EffectiveCategory).where(EffectiveCategory.document_id == doc.id))
    report = result["report"]
    for key in definitions():
        session.add(
            EffectiveCategory(
                document_id=doc.id,
                class_id=key,
                evidence_generation=doc.evidence_generation,
                contract=contracts()[key],
                classification_generation=report.get("stage_generations", {}).get(
                    "classification", ""
                ),
                selected=key in report.get("selected_classes", []),
                origin=report.get("category_origins", {}).get(key, "model"),
            )
        )


async def project(session, doc, result):
    await project_categories(session, doc, result)
    report = result["report"]
    from hermione.understanding.identity import publish_mentions

    if "entities" in report:
        await publish_mentions(session, doc.id, report["entities"], doc.evidence_generation)

    from hermione.associations.indexing import synchronize
    from hermione.associations.queue import enqueue

    if await synchronize(session, doc, result):
        await enqueue(session, doc.id)


def category_condition(class_id):
    """One applicability rule for library, retrieval and future matching consumers."""
    from hermione.understanding.service import stage_generations

    if class_id not in definitions():
        raise ValueError("invalid_category")
    return (
        select(EffectiveCategory.document_id)
        .where(
            EffectiveCategory.document_id == Document.id,
            EffectiveCategory.class_id == class_id,
            EffectiveCategory.evidence_generation == Document.evidence_generation,
            EffectiveCategory.contract == contracts()[class_id],
            EffectiveCategory.selected.is_(True),
            (EffectiveCategory.origin == "user")
            | (
                EffectiveCategory.classification_generation
                == stage_generations()["classification"]
            ),
        )
        .exists()
    )


async def invalidate_source(session, doc):
    from sqlalchemy import update

    state = await session.get(UnderstandingState, doc.id)
    if state:
        state.summary_stale = True
        await session.execute(
            delete(EffectiveCategory).where(EffectiveCategory.document_id == doc.id)
        )
        await session.execute(
            update(Summary).where(Summary.document_id == doc.id).values(is_current=False)
        )
        from hermione.understanding.identity import publish_mentions

        await publish_mentions(session, doc.id, {"mentions": []}, doc.evidence_generation)
        from hermione.associations.indexing import invalidate_document

        await invalidate_document(session, doc.id)
