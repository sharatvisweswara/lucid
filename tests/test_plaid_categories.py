"""Current category reads combine one immutable provider observation and its exact supplement."""

from sqlalchemy import func, select

from lucid.db import async_session
from lucid.docs.service import get_document
from lucid.models.knowledge import Document, Source, SourceObservation, Stream, StreamKind
from lucid.streams.observations import store_observation
from lucid.streams.plaid_categories import append_category_supplement, current_categories


async def test_version_bound_categories_leave_historical_document_unchanged():
    async with async_session() as session, session.begin():
        stream = Stream(kind=StreamKind.plaid, url="plaid:fixture")
        source = Source(name="plaid")
        session.add_all([stream, source])
        await session.flush()
        doc = Document(
            title="Fixture transaction",
            content_type="text/markdown",
            source_id=source.id,
            stream_id=stream.id,
            external_id="fixture:transaction",
            source_meta={"provider": "plaid"},
        )
        session.add(doc)
        await session.flush()
        doc_id, stream_id, key = doc.id, stream.id, doc.external_id

    original = await store_observation(stream_id, "transaction", key, {"status": "posted"}, doc_id)
    meta = {
        "provider": "plaid",
        "observation_fingerprint": original.fingerprint,
        "source_observation_id": original.id,
    }
    async with async_session() as session, session.begin():
        (await session.get(Document, doc_id)).source_meta = meta
    pfc = {"primary": "TRAVEL", "detailed": "TRAVEL_AIRLINES"}
    async with async_session() as session, session.begin():
        assert await append_category_supplement(
            session, original, {"personal_finance_category": pfc}
        )
        assert await append_category_supplement(
            session, original, {"merchant_category_code": "0123"}
        )
        assert not await append_category_supplement(
            session, original, {"merchant_category_code": "0123"}
        )
    detail = await get_document(doc_id)
    assert detail.source_meta["plaid_transaction_categories"] == {
        "personal_finance_category": pfc,
        "merchant_category_code": "0123",
    }
    async with async_session() as session:
        assert (await session.get(Document, doc_id)).source_meta == meta
        assert (await session.get(SourceObservation, original.id)).payload == {"status": "posted"}
        assert await session.scalar(select(func.count()).select_from(SourceObservation)) == 3

    corrected = await store_observation(
        stream_id,
        "transaction",
        key,
        {"status": "posted", "merchant_category_code": "6789"},
        doc_id,
    )
    async with async_session() as session, session.begin():
        doc = await session.get(Document, doc_id)
        assert await current_categories(session, doc) == {}
        doc.source_meta = {
            **meta,
            "source_observation_id": corrected.id,
            "observation_fingerprint": corrected.fingerprint,
        }
        assert await current_categories(session, doc) == {"merchant_category_code": "6789"}
        assert not await append_category_supplement(
            session, corrected, {"merchant_category_code": "0123"}
        )
    await store_observation(stream_id, "transaction", key, {"status": "removed"}, doc_id)
    assert "plaid_transaction_categories" not in (await get_document(doc_id)).source_meta
