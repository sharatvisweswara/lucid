"""Use the existing native worker queue; dirty observations survive enqueue failure."""

from sqlalchemy import select

from hermione.associations.indexing import enabled
from hermione.config import settings
from hermione.models.knowledge import AssociationObservation


async def enqueue(session, document_id):
    if not enabled(document_id):
        return False
    from hermione.workers.associations import refresh_associations
    from hermione.workers.streams import _is_duplicate_queueing_lock

    try:
        async with session.begin_nested():
            raw = await (await session.connection()).get_raw_connection()
            await refresh_associations.configure(
                connection=raw.driver_connection,
                queueing_lock=f"associations:{document_id}",
                lock=f"associations:{document_id}",
            ).defer_async(document_id=str(document_id))
    except Exception as exc:
        if not _is_duplicate_queueing_lock(exc):
            return False
    return True


async def catch_up():
    if not enabled():
        return
    from hermione.db import async_session

    async with async_session() as session:
        documents = (
            await session.scalars(
                select(AssociationObservation.document_id)
                .where(
                    AssociationObservation.document_id.in_(settings.association_pilot_documents),
                    AssociationObservation.dirty.is_(True),
                    ~AssociationObservation.coverage["pilot_limit"].as_boolean().is_(True),
                )
                .distinct()
                .limit(3)
            )
        ).all()
        for document_id in documents:
            await enqueue(session, document_id)
        await session.commit()
