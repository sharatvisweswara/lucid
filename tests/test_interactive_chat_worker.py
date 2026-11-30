"""Native interactive jobs run independently of timers and held jobs."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from lucid.chat.agent import ChatAgentResult, ChatAgentStreamUpdate
from lucid.chat.turns import claim_turn, create_turn, get_turn, retry_turn
from lucid.db import async_session
from lucid.models.knowledge import ChatTurn
from lucid.workers.chat import INTERACTIVE_QUEUE, enqueue_chat_turn
from lucid.workers.interactive_chat import build_app, reconcile, recover_deliveries


async def submit():
    return (
        await create_turn(
            conversation_id=None, content="Synthetic question", idempotency_key=str(uuid.uuid4())
        )
    ).turn.id


async def defer(ident, app):
    return await enqueue_chat_turn(str(ident), queue_app=app)


async def test_interactive_worker_serves_only_its_turn_and_never_queues_maintenance(monkeypatch):
    calls = []

    async def answer(**kwargs):
        calls.append(kwargs["conversation_id"])
        yield ChatAgentStreamUpdate(
            kind="completed",
            result=ChatAgentResult(
                content="Fixture answer", citation_document_ids=[], tool_trace=[]
            ),
        )

    monkeypatch.setattr("lucid.workers.chat.stream_chat_turn", answer)
    app = build_app()
    ident = await submit()
    async with app.open_async():
        ids = await asyncio.gather(defer(ident, app), defer(ident, app))
        assert ids[0] == ids[1]
        async with async_session() as db, db.begin():
            await db.execute(
                text("""INSERT INTO procrastinate_jobs(queue_name,task_name,args)
                VALUES ('chat','reconcile_chat_turns',jsonb_build_object('timestamp',0)),
                       ('poll','poll_stream','{}')""")
            )
        await reconcile(app)
        await reconcile(app)
        await app.run_worker_async(queues=[INTERACTIVE_QUEUE], wait=False)
    assert len(calls) == 1 and (await get_turn(ident)).status == "succeeded"
    async with async_session() as db:
        assert (
            await db.execute(
                text("SELECT queue_name,status::text FROM procrastinate_jobs ORDER BY id")
            )
        ).all() == [(INTERACTIVE_QUEUE, "succeeded"), ("chat", "todo"), ("poll", "todo")]


async def test_due_turn_expires_locally_and_user_retry_gets_fresh_job(monkeypatch):
    ident = await submit()
    app = build_app()
    async with app.open_async():
        job = await defer(ident, app)
        async with async_session() as db, db.begin():
            (await db.get(ChatTurn, ident)).deadline_at = datetime.now(UTC) - timedelta(seconds=1)
        # Even before a sweep, an overdue delivery cannot transfer the prompt.
        assert await claim_turn(ident, job) is None
        assert (await get_turn(ident)).error_code == "turn_timeout"
        await retry_turn(ident)
        assert await claim_turn(ident, job, registered=True) is None
        new_job = await defer(ident, app)
        assert new_job != job
        assert await claim_turn(ident, job) is None


async def test_interrupted_model_execution_needs_user_retry():
    ident = await submit()
    app = build_app()
    async with app.open_async():
        job = await defer(ident, app)
    async with async_session() as db, db.begin():
        await db.execute(
            text("UPDATE procrastinate_jobs SET status='doing' WHERE id=:job"), {"job": job}
        )
    assert await claim_turn(ident, job)
    await recover_deliveries()
    assert (await get_turn(ident)).error_code == "worker_interrupted"
    async with async_session() as db:
        assert (
            await db.scalar(
                text("SELECT status::text FROM procrastinate_jobs WHERE id=:job"), {"job": job}
            )
            == "aborted"
        )


async def test_reconciliation_expires_only_interactive_turns_with_held_job_untouched():
    held, fresh = await submit(), await submit()
    app = build_app()
    async with app.open_async():
        old_job = await defer(held, app)
        await defer(fresh, app)
        async with async_session() as db, db.begin():
            await db.execute(
                text("UPDATE procrastinate_jobs SET queue_name='chat' WHERE id=:id"),
                {"id": old_job},
            )
            for ident in (held, fresh):
                (await db.get(ChatTurn, ident)).deadline_at = datetime.now(UTC) - timedelta(
                    seconds=5
                )
        await reconcile(app)
        assert (await get_turn(fresh)).error_code == "turn_timeout"
        assert (await get_turn(held)).status == "queued"
