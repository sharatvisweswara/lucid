"""Read Plaid's latest categories without modifying the document's reviewed evidence."""

from sqlalchemy import select

from lucid.ingest.streams.plaid_client import CATEGORY_FIELDS, transaction_categories
from lucid.models.knowledge import SourceObservation
from lucid.understanding.evidence import fingerprint

SUPPLEMENT_TYPE = "transaction_categories"


async def _supplement(session, observation):
    row = await session.scalar(
        select(SourceObservation)
        .where(
            SourceObservation.stream_id == observation.stream_id,
            SourceObservation.external_id == observation.external_id,
            SourceObservation.record_type == SUPPLEMENT_TYPE,
        )
        .order_by(SourceObservation.id.desc())
        .limit(1)
    )
    if row and (
        row.payload.get("observation_id") == observation.id
        and row.payload.get("observation_fingerprint") == observation.fingerprint
    ):
        return row.payload
    return {}


async def current_categories(session, doc):
    """Resolve ordinary facts first, supplemented only for that same observation version."""
    observation = await session.scalar(
        select(SourceObservation)
        .where(
            SourceObservation.stream_id == doc.stream_id,
            SourceObservation.external_id == doc.external_id,
            SourceObservation.record_type == "transaction",
        )
        .order_by(SourceObservation.id.desc())
        .limit(1)
    )
    meta = doc.source_meta or {}
    if (
        observation is None
        or observation.document_id != doc.id
        or observation.id != meta.get("source_observation_id")
        or observation.fingerprint != meta.get("observation_fingerprint")
        or observation.payload.get("status") == "removed"
    ):
        return {}
    return {
        **transaction_categories(await _supplement(session, observation)),
        **transaction_categories(observation.payload),
    }


async def append_category_supplement(session, observation, supplied):
    """Stage missing fields from a matching provider read under the caller's stream poll lock."""
    if observation.record_type != "transaction" or observation.payload.get("status") == "removed":
        return False
    saved = await _supplement(session, observation)
    previous = transaction_categories(saved)
    withdrawn = set(saved.get("withdrawn", ()))
    ordinary = transaction_categories(observation.payload)
    merged = {
        **previous,
        **{
            k: v
            for k, v in transaction_categories(supplied).items()
            if k not in ordinary and k not in withdrawn
        },
    }
    if merged == previous:
        return False
    _append(session, observation, merged, withdrawn)
    return True


async def reconcile_category_modification(session, observation, facts, withdrawn):
    """Respect corrections and avoid rerunning models just to confirm a historical supplement."""
    old = observation.payload
    old_core = {k: v for k, v in old.items() if k not in CATEGORY_FIELDS}
    new_core = {k: v for k, v in facts.items() if k not in CATEGORY_FIELDS}
    if old_core != new_core:
        return facts  # A different posting version cannot inherit the old supplement.

    old_categories = transaction_categories(old)
    reported = transaction_categories(facts)
    # On an otherwise identical posting, missing data cannot withdraw a source value.
    updated = {
        **new_core,
        **{k: v for k, v in old_categories.items() if k not in withdrawn},
        **reported,
    }
    saved = await _supplement(session, observation)
    supplemental = transaction_categories(saved)
    if not supplemental:
        return updated
    visible = {**supplemental, **old_categories}
    if withdrawn & old_categories.keys() or any(visible.get(k) != v for k, v in reported.items()):
        return updated  # A real ordinary source change creates its own evidence generation.

    removed = withdrawn & supplemental.keys()
    if removed:
        remaining = {k: v for k, v in supplemental.items() if k not in removed}
        _append(session, observation, remaining, set(saved.get("withdrawn", ())) | removed)
    return old


def _append(session, observation, categories, withdrawn):
    payload = {
        "observation_id": observation.id,
        "observation_fingerprint": observation.fingerprint,
        **categories,
    }
    if withdrawn:
        payload["withdrawn"] = sorted(withdrawn)
    session.add(
        SourceObservation(
            stream_id=observation.stream_id,
            external_id=observation.external_id,
            record_type=SUPPLEMENT_TYPE,
            payload=payload,
            fingerprint=fingerprint(payload),
            document_id=observation.document_id,
        )
    )
