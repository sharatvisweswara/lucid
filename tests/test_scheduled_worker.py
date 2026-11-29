"""Scoped schedule subscribers, native recovery, and disarmed archive behavior."""

import asyncio
import os
import runpy
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
from sqlalchemy import text

from lucid.activity.service import list_activity
from lucid.db import async_session
from lucid.workers import scheduled


async def job(s, queue, name, status="todo"):
    return await s.scalar(
        text("""
        INSERT INTO procrastinate_jobs(queue_name, task_name, args, status)
        VALUES (:queue, :name, '{}', cast(:status as procrastinate_job_status)) RETURNING id
    """),
        {"queue": queue, "name": name, "status": status},
    )


async def test_owned_stale_deliveries_release_without_pruning_other_workers():
    async with async_session() as s, s.begin():
        owned = await job(s, scheduled.EXECUTION, "run_scheduled_ai", "doing")
        held = await job(s, "rename-maintenance-hold", "run_scheduled_ai", "doing")
        other = await job(s, scheduled.EXECUTION, "another_task", "doing")
        live = await job(s, scheduled.DISPATCH, "schedule_ai_tick", "doing")
        worker = await s.scalar(
            text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id")
        )
        await s.execute(
            text("UPDATE procrastinate_jobs SET worker_id=:w WHERE id=:j"),
            {"w": worker, "j": live},
        )
    await scheduled.recover_deliveries()
    async with async_session() as s:
        states = dict(
            (await s.execute(text("SELECT id,status::text FROM procrastinate_jobs"))).all()
        )
        assert states[owned] == "aborted"
        assert all(states[j] == "doing" for j in (held, other, live))
    target, _ = scheduled.build_app()
    assert await target.job_manager.prune_stalled_workers(0) == []
    assert {n for n, _ in target.periodic_registry.periodic_tasks} == {"schedule_ai_tick"}


async def test_subscribers_start_without_consuming_foreign_jobs():
    async with async_session() as s, s.begin():
        ordinary = await job(s, "ingest", "process_document")
        bank = await job(s, "plaid-production-poll", "poll_stream")
    env = {
        **os.environ,
        "DATABASE_URL": os.environ["TEST_DATABASE_URL"],
        "LUCID_ENV_FILE": "/dev/null",
    }
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "lucid.workers.scheduled",
        env=env,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(35):
            while (await list_activity(category="scheduled_ai"))["worker_status"] != "online":
                assert child.returncode is None
                await asyncio.sleep(0.3)
        async with async_session() as s:
            assert (
                await s.scalar(
                    text("""
                SELECT count(*) FROM procrastinate_jobs WHERE id=ANY(:ids)
                AND status='todo' AND attempts=0
            """),
                    {"ids": [ordinary, bank]},
                )
                == 2
            )
    finally:
        if child.returncode is None:
            child.terminate()
        await asyncio.wait_for(child.wait(), timeout=20)
    assert child.returncode == 0
    assert (await list_activity(category="scheduled_ai"))["worker_status"] == "offline"


async def test_restore_disarms_schedules_marks_uncertain_and_preserves_ordinary_work():
    ident, run = uuid4(), uuid4()
    async with async_session() as s, s.begin():
        await s.execute(
            text("""
            INSERT INTO ai_schedules (id,revision,definition,enabled,archived,next_due_at)
            VALUES (:id,1,'{}',true,false,now())
        """),
            {"id": ident},
        )
        await s.execute(
            text("""
            INSERT INTO scheduled_ai_runs(id,schedule_id,revision,trigger,status,scheduled_for,
                window_start,window_end,snapshot,coverage,attempt)
            VALUES (:run,:id,1,'scheduled','running',now(),now(),now(),'{}','{}',1)
        """),
            {"id": ident, "run": run},
        )
        await s.execute(
            text("""
            INSERT INTO scheduled_ai_attempts(run_id,number,claim,status,dispatched_at)
            VALUES (:run,1,:claim,'running',now())
        """),
            {"run": run, "claim": uuid4()},
        )
        pending = await job(s, scheduled.EXECUTION, "run_scheduled_ai")
        ordinary = await job(s, "ingest", "process_document")
    module = Path(__file__).resolve().parents[1] / "scripts/backup_restore/backup_restore.py"
    sql = runpy.run_path(str(module))["RECONCILE"]
    url = os.environ["TEST_DATABASE_URL"].replace("postgresql+psycopg:", "postgresql:")
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
        await connection.execute(sql)
    async with async_session() as s:
        assert (
            await s.scalar(
                text("SELECT count(*) FROM ai_schedules WHERE enabled OR next_due_at IS NOT NULL")
            )
            == 0
        )
        assert (
            await s.execute(text("SELECT status,error_code FROM scheduled_ai_runs"))
        ).one() == ("interrupted", "model_outcome_unknown")
        states = dict(
            (await s.execute(text("SELECT id,status::text FROM procrastinate_jobs"))).all()
        )
        assert states[pending] == "cancelled" and states[ordinary] == "todo"
    feed = await list_activity(category="scheduled_ai", run_id=str(run))
    assert [e["status"] for e in feed["items"]] == ["interrupted"]
    assert not any(e["run_id"] == str(run) for e in feed["active"])
