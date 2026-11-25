"""Generic provider observations; callers serialize writes with the source poll lock."""

from sqlalchemy import select, update

from hermione.db import async_session
from hermione.models.knowledge import SourceObservation
from hermione.understanding.evidence import fingerprint


async def latest_observation(stream_id, record_type, external_id):
    async with async_session() as session:
        return await session.scalar(
            select(SourceObservation)
            .where(
                SourceObservation.stream_id == stream_id,
                SourceObservation.record_type == record_type,
                SourceObservation.external_id == external_id,
            )
            .order_by(SourceObservation.id.desc())
            .limit(1)
        )


async def store_observation(stream_id, record_type, external_id, payload, document_id=None):
    """Append changed facts, including a return to an older value; never overwrite history."""
    latest = await latest_observation(stream_id, record_type, external_id)
    digest = fingerprint(payload)
    if latest is not None and latest.fingerprint == digest:
        return latest
    async with async_session() as session:
        row = SourceObservation(
            stream_id=stream_id,
            record_type=record_type,
            external_id=external_id,
            fingerprint=digest,
            payload=payload,
            document_id=document_id,
        )
        session.add(row)
        await session.commit()
        return row


async def bind_observation(observation_id, document_id):
    """Attach a derived view after processing; provider payloads remain immutable."""
    async with async_session() as session:
        await session.execute(
            update(SourceObservation)
            .where(
                SourceObservation.id == observation_id,
            )
            .values(document_id=document_id)
        )
        await session.commit()
