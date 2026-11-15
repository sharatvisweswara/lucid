"""Synthetic local-only data and a restricted queue worker; invoked in disposable containers."""

import asyncio
import sys

from sqlalchemy import select, text

from hermione.db import async_session
from hermione.models.knowledge import (
    ChatConversation,
    ChatMessage,
    Chunk,
    Document,
    DocumentStatus,
    IntelligenceSession,
    Link,
    Source,
    Stream,
    StreamKind,
    Summary,
)
from hermione.secrets import new_encrypted_secret

TOKEN = "synthetic-d4-offline-token"
TEXT = "# D4 baseline\nCopper kestrels remember the private library."


async def seed():
    from hermione.chat.turns import claim_turn, create_turn, record_progress

    async with async_session() as session:
        source = await session.scalar(select(Source).where(Source.name == "note"))
        docs = [
            Document(
                title=f"D4 fixture {i}",
                source_id=source.id,
                content_type="text/markdown",
                raw_content=TEXT.encode(),
                normalized_content=TEXT,
                canonical_json={"synthetic": True},
                status=DocumentStatus.ready,
            )
            for i in range(2)
        ]
        session.add_all(docs)
        secret = new_encrypted_secret(TOKEN)
        session.add(secret)
        await session.flush()
        session.add(
            Stream(
                kind=StreamKind.github,
                url="https://invalid.local/d4-fixture",
                title="D4 synthetic connector",
                enabled=False,
                secret_id=secret.id,
            )
        )
        for doc in docs:
            session.add(
                Summary(
                    document_id=doc.id,
                    summary="Copper kestrels summary",
                    abstract="D4 fixture abstract",
                )
            )
            session.add(
                Chunk(
                    document_id=doc.id,
                    position=0,
                    content=TEXT,
                    embedding=[1.0, 0.0, 0.0],
                    section_path="D4 baseline",
                    page=1,
                )
            )
        session.add(
            Link(
                from_document_id=docs[0].id,
                to_document_id=docs[1].id,
                link_type="related",
                score=0.9,
                evidence="Synthetic D4 evidence",
            )
        )
        session.add(
            Document(
                title="D4 interrupted document",
                source_id=source.id,
                content_type="text/plain",
                raw_content=b"interrupted",
                status=DocumentStatus.processing,
            )
        )
        session.add(
            IntelligenceSession(mode="ask", query="interrupted fixture", status="processing")
        )
        conv = ChatConversation(title="D4 saved citations", preview="fixture")
        session.add(conv)
        await session.flush()
        session.add(
            ChatMessage(
                conversation_id=conv.id,
                position=0,
                role="assistant",
                content="Copper kestrels [1].",
                citations=[
                    {
                        "document_id": str(docs[0].id),
                        "title": docs[0].title,
                        "summary": "Copper kestrels summary",
                    }
                ],
            )
        )
        await session.commit()
    turn = await create_turn(
        conversation_id=None, content="D4 interrupted chat", idempotency_key="d4-interrupted"
    )
    await claim_turn(turn.turn.id)
    await record_progress(
        turn.turn.id,
        event="assistant_snapshot",
        assistant_draft="Persisted partial draft",
        phase="answering",
    )
    async with async_session() as session:
        await session.execute(
            text(
                "INSERT INTO procrastinate_jobs(queue_name,task_name,args) "
                "VALUES ('d4-probe','d4_probe','{}')"
            )
        )
        await session.execute(text("INSERT INTO procrastinate_workers DEFAULT VALUES"))
        await session.execute(
            text(
                "INSERT INTO procrastinate_jobs"
                "(queue_name,task_name,status,worker_id) "
                "SELECT 'd4-interrupted','never_replay','doing',id "
                "FROM procrastinate_workers LIMIT 1"
            )
        )
        await session.commit()
    print("Seeded corpus, citations, encrypted disabled connector, pending and interrupted work.")


async def verify():
    from hermione.chat.service import _load_citations
    from hermione.query import service as query
    from hermione.streams.service import get_streams, resolve_stream_secret

    streams = await get_streams(kind=StreamKind.github)
    assert len(streams) == 1 and not streams[0].enabled
    assert await resolve_stream_secret(streams[0], legacy_account="token") == TOKEN
    async with async_session() as session:
        docs = (
            await session.scalars(
                select(Document)
                .where(Document.status == DocumentStatus.ready)
                .order_by(Document.title)
            )
        ).all()
        assert len(docs) == 2
        assert all(
            d.normalized_content == TEXT
            and d.raw_content == TEXT.encode()
            and d.canonical_json == {"synthetic": True}
            for d in docs
        )
        assert await session.scalar(text("SELECT count(*) FROM summaries")) == 2
        assert await session.scalar(text("SELECT count(*) FROM chunks")) == 2
        assert await session.scalar(text("SELECT count(*) FROM links")) == 1
        assert (
            await session.scalar(text("SELECT count(*) FROM documents WHERE status='failed'")) == 1
        )
        assert (
            await session.scalar(
                text("SELECT count(*) FROM intelligence_sessions WHERE status='failed'")
            )
            == 1
        )
        assert (
            await session.scalar(
                text(
                    "SELECT count(*) FROM procrastinate_jobs "
                    "WHERE status='todo' AND task_name='d4_probe'"
                )
            )
            == 1
        )
        assert (
            await session.scalar(
                text(
                    "SELECT count(*) FROM procrastinate_jobs "
                    "WHERE status='failed' AND task_name='never_replay'"
                )
            )
            == 1
        )
        assert await session.scalar(text("SELECT count(*) FROM procrastinate_workers")) == 0
        assert (
            await session.scalar(
                text(
                    "SELECT assistant_draft FROM chat_turns "
                    "WHERE status='failed' AND error_code='backup_interrupted'"
                )
            )
            == "Persisted partial draft"
        )
        assert (
            await session.scalar(
                text("SELECT count(*) FROM chat_turn_events WHERE event='message_failed'")
            )
            == 1
        )
        assert (
            await session.scalar(
                text("SELECT count(*) FROM chat_messages WHERE citations IS NOT NULL")
            )
            == 1
        )

    # Deterministic embedding seam: real Postgres vector + FTS + RRF retrieval, no providers.
    async def embed(_query):
        return [1.0, 0.0, 0.0]

    query.embed_query = embed
    hits = await query.search("Copper kestrels", limit=5)
    assert {h.document_id for h in hits} == {d.id for d in docs}
    citations = await _load_citations([str(h.document_id) for h in hits])
    assert len(citations) == 2
    assert all(c["summary"] == "Copper kestrels summary" for c in citations)
    print(
        "PASS restored: 2 ready documents/raw/normalized/canonical, 2 summaries/chunks/vectors, "
        "1 relationship, saved citations, hybrid retrieval and 2 resolved citations; "
        "separate target worker decrypted connector; interrupted jobs/doc/chat/ask failed; "
        "pending job retained; partial chat draft retained."
    )


async def consume():
    import procrastinate

    from hermione.config import settings

    app = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=settings.database_url.replace("postgresql+psycopg://", "postgresql://")
        )
    )

    @app.task(name="d4_probe", queue="d4-probe")
    async def probe():
        async with async_session() as session:
            await session.execute(
                text(
                    "INSERT INTO intelligence_sessions(mode,query,status) "
                    "VALUES ('search','d4 queue consumed','ready')"
                )
            )
            await session.commit()

    async with app.open_async():
        await app.run_worker_async(queues=["d4-probe"], wait=False, delete_jobs="never")
    async with async_session() as session:
        assert (
            await session.scalar(
                text(
                    "SELECT count(*) FROM procrastinate_jobs "
                    "WHERE task_name='d4_probe' AND status='succeeded'"
                )
            )
            == 1
        )
        assert (
            await session.scalar(
                text("SELECT count(*) FROM intelligence_sessions WHERE query='d4 queue consumed'")
            )
            == 1
        )
        assert (
            await session.scalar(
                text(
                    "SELECT count(*) FROM procrastinate_jobs "
                    "WHERE task_name='never_replay' AND status='failed'"
                )
            )
            == 1
        )
    print(
        "PASS separate restricted Procrastinate worker consumed pending job exactly once; "
        "interrupted job was not replayed."
    )


asyncio.run({"seed": seed, "verify": verify, "consume": consume}[sys.argv[1]]())
