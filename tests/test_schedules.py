"""Schedule behavior through the real API, database and task functions using a fake model."""

import asyncio
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from lucid.api.app import app
from lucid.db import async_session
from lucid.models.knowledge import (
    AISchedule,
    AIScheduleRevision,
    ChatConversation,
    ChatMessage,
    ChatTurn,
    ScheduledAIAttempt,
    ScheduledAIRun,
    Stream,
    StreamKind,
)
from lucid.schedules import calendar, runner, service
from lucid.schedules.profiles import _choices
from lucid.schedules.schemas import Definition

D = datetime.fromisoformat


def test_dst_preview_and_calendar_windows():
    assert calendar.upcoming(
        "30 2 * * *", "America/Los_Angeles", D("2026-03-07T12:00:00+00:00")
    ) == [D("2026-03-09T09:30:00+00:00")]
    assert calendar.upcoming(
        "30 1 * * *", "America/Los_Angeles", D("2026-11-01T08:31:00+00:00")
    ) == [D("2026-11-02T09:30:00+00:00")]
    assert calendar.upcoming(
        "15 2 * * *", "Australia/Lord_Howe", D("2026-10-03T12:00:00+00:00")
    ) == [D("2026-10-04T15:15:00+00:00")]
    start, end = calendar.bounds(
        D("2026-03-09T18:00:00+00:00"), "America/Los_Angeles", "previous_day"
    )
    assert end - start == timedelta(hours=23)
    start, end = calendar.bounds(
        D("2026-11-02T18:00:00+00:00"), "America/Los_Angeles", "previous_week"
    )
    assert end - start == timedelta(days=7, hours=1)
    assert (
        calendar.upcoming("0 9 29 2 *", "UTC", D("2026-01-01T00:00:00+00:00"))[0]
        .date()
        .isoformat()
        == "2028-02-29"
    )
    count, last, prior = calendar.due_range("* * * * *", "America/Los_Angeles", start, end)
    assert count == 7 * 24 * 60 + 1 and last == end and prior == end - timedelta(minutes=1)
    with pytest.raises(ValueError):
        calendar.spec("0 0 31 2 *")


@pytest.fixture
async def setup(monkeypatch):
    async with async_session() as s, s.begin():
        source = Stream(kind=StreamKind.email, title="Test inbox", url="imap://fixture.invalid")
        s.add(source)
        await s.flush()
    profile, _ = next(_choices())
    from unittest.mock import AsyncMock

    monkeypatch.setattr(
        "lucid.schedules.profiles.advertised_models", AsyncMock(return_value={profile["model"]})
    )
    body = Definition(
        name="Morning notes",
        prompt="Summarize requests with citations",
        cron="0 7 * * *",
        timezone="America/Los_Angeles",
        window="previous_day",
        profile_id=profile["id"],
        scope={"stream_ids": [source.id], "time_basis": "received", "account_ids": []},
    )

    async def skip_http_enqueue(row):
        return row

    monkeypatch.setattr("lucid.api.routers.schedules.enqueue_if_ready", skip_http_enqueue)
    return body


async def test_manual_and_preview_api_idempotency_pause_edit_and_archive(setup):
    body = setup.model_dump(mode="json")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        due = (
            await c.post(
                "/api/schedules/preview", json={"cron": body["cron"], "timezone": body["timezone"]}
            )
        ).json()
        assert len(due["occurrences"]) == 3
        assert (
            await c.post("/api/schedules/preview", json={"cron": "garbage", "timezone": "UTC"})
        ).status_code == 422
        created = (await c.post("/api/schedules", json=body)).json()
        path = "/api/schedules/" + created["id"]
        edited = await c.put(path, json={**body, "name": "Changed"}, headers={"If-Match": "1"})
        assert edited.json()["revision"] == 2
        assert (await c.put(path, json=body, headers={"If-Match": "1"})).status_code == 409
        assert (await c.post(path + "/pause")).json()["next_due_at"] is None
        result = await asyncio.gather(
            *[c.post(path + "/run", headers={"Idempotency-Key": "first"}) for _ in range(2)]
        )
        assert all(r.status_code == 202 for r in result)
        run = result[0].json()
        assert run["id"] == result[1].json()["id"] and run["conversation_id"]
        assert (
            await c.post(path + "/run", headers={"Idempotency-Key": "other"})
        ).status_code == 409
        cancel = "/api/schedules/runs/" + run["id"] + "/cancel"
        assert (await c.post(cancel)).json()["status"] == "cancelled"
        retry = cancel.replace("/cancel", "/retry")
        for _ in range(2):
            assert (await c.post(retry, headers={"Idempotency-Key": "again"})).json()[
                "attempt"
            ] == 2
        assert (await c.post(path + "/resume")).json()["next_due_at"]
        assert (await c.get("/api/schedules/runs", params={"schedule_id": created["id"]})).json()[
            "items"
        ][0]["revision"] == 2
        assert (await c.delete(path)).status_code == 204
        assert (await c.get("/api/schedules")).json()["items"] == []
        assert (await c.get(path)).json()["archived"]
        assert (
            await c.post("/api/schedules/test", json=body, headers={"Idempotency-Key": "first"})
        ).status_code == 409
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(ChatConversation)) == 1
        assert await s.scalar(select(func.count()).select_from(AIScheduleRevision)) == 2


async def test_dispatchers_coalesce_race_and_hold_due_cursor_on_overlap(setup):
    entry = await service.save(setup)
    first = D("2026-11-23T15:00:00+00:00")
    async with async_session() as s, s.begin():
        (await s.get(AISchedule, entry["id"])).next_due_at = first
    now = first + timedelta(days=2, hours=2)
    await asyncio.gather(service.tick(now), service.tick(now))
    async with async_session() as s:
        runs = list(await s.scalars(select(ScheduledAIRun).order_by(ScheduledAIRun.scheduled_for)))
        assert [r.status for r in runs] == ["skipped", "queued"]
        assert runs[0].coverage["skipped_count"] == 2 and runs[0].turn_id is None
        assert runs[1].scheduled_for == first + timedelta(days=2) and runs[1].turn_id
        assert runs[1].window_end == D("2026-11-25T08:00:00+00:00")
    await service.tick(now + timedelta(days=1))
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(ScheduledAIRun)) == 2
        assert (await s.get(AISchedule, entry["id"])).next_due_at < now + timedelta(days=1)


async def test_model_crash_after_dispatch_retry_fence_and_single_result(setup, monkeypatch):
    entered = asyncio.Event()
    leave = asyncio.Event()

    async def old(**k):
        await k["persist_manifest"]({"sources": []})
        await k["mark_dispatched"]()
        entered.set()
        await leave.wait()
        return "stale", [], {}

    monkeypatch.setattr("lucid.schedules.execution.execute_scheduled", old)
    run = await service.manual("test-draft", draft=setup)
    id = run["id"]
    task = asyncio.create_task(runner.execute(id, 1, 11))
    await asyncio.wait_for(entered.wait(), 3)
    await runner.recover(service.get_now() + timedelta(minutes=5))
    async with async_session() as s:
        r = await s.get(ScheduledAIRun, id)
        assert (r.status, r.error_code) == ("interrupted", "model_outcome_unknown")
    await runner.retry_run(id, "same-prompt")

    async def success(**k):
        assert k["manifest"] == {"sources": []}
        await k["mark_dispatched"]()
        return "new result", [], {"eligible_count": 0, "reviewed_count": 0, "partial": False}

    monkeypatch.setattr("lucid.schedules.execution.execute_scheduled", success)
    await asyncio.gather(runner.execute(id, 2, 12), runner.execute(id, 2, 13))
    leave.set()
    await task
    async with async_session() as s:
        r = await s.get(ScheduledAIRun, id)
        assert (r.status, r.attempt) == ("succeeded", 2)
        assert (await s.get(ChatMessage, r.assistant_message_id)).content == "new result"
        assert (await s.get(ChatTurn, r.turn_id)).status == "succeeded"
        assert [
            a.status
            for a in await s.scalars(
                select(ScheduledAIAttempt).order_by(ScheduledAIAttempt.number)
            )
        ] == ["interrupted", "succeeded"]


async def test_invalid_scope_paused_downtime_and_unstarted_cancellation(setup, monkeypatch):
    async with async_session() as s, s.begin():
        bank = Stream(
            kind=StreamKind.plaid,
            title="Synthetic bank",
            url="plaid:synthetic",
            config={
                "account_ids": ["secret-fixture-id"],
                "display": {"accounts": {"secret-fixture-id": {"name": "Checking"}}},
            },
        )
        s.add(bank)
        await s.flush()
    choices = await service.sources()
    choice = next(item for item in choices if item["kind"] == "plaid")
    assert choice["local_only"] and "secret-fixture-id" not in str(choice)
    from lucid.api.errors import APIError
    from lucid.schedules.schemas import Scope

    raw = setup.model_copy(
        update={"scope": Scope(time_basis="posted", stream_ids=[bank.id], account_ids=["invalid"])}
    )
    with pytest.raises(APIError) as err:
        await service.save(raw)
    assert err.value.code == "invalid_account"
    raw = setup.model_copy(
        update={
            "scope": Scope(
                time_basis="posted",
                stream_ids=[bank.id],
                account_ids=[choice["accounts"][0]["id"]],
            )
        }
    )
    entry = await service.save(raw)
    await service.set_state(entry["id"], "pause")
    await service.tick(service.get_now() + timedelta(days=20))
    assert not (await service.history(entry["id"], 3, None))["items"]
    r = await service.manual("manual-on-paused", schedule_id=entry["id"])
    await runner.cancel_run(r["id"])

    async def never(**kwargs):
        pytest.fail("Cancelled queued run dispatched inference")

    monkeypatch.setattr("lucid.schedules.execution.execute_scheduled", never)
    await runner.execute(r["id"], 1, 1)
    async with async_session() as s:
        assert (await s.get(ScheduledAIRun, r["id"])).status == "cancelled"


async def test_missing_enqueue_recovers_using_real_native_queue(setup, monkeypatch):
    import os

    import procrastinate

    from lucid.workers import app as general_app
    from lucid.workers import schedules
    from lucid.workers.run import ORDINARY_QUEUES

    # Materialize the run without HTTP delivery to rehearse a post-commit crash.
    q = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=os.environ["TEST_DATABASE_URL"].replace(
                "postgresql+psycopg://", "postgresql://"
            )
        )
    )
    _, _, dispatch = schedules.register_tasks(q)
    assert dispatch.name in {name for name, _ in q.periodic_registry.periodic_tasks}
    assert dispatch.name not in {name for name, _ in general_app.periodic_registry.periodic_tasks}
    r = await service.manual("recover-delivery", draft=setup)

    async def synthetic(**kw):
        await kw["persist_manifest"]({"empty": True})
        return "No matching records.", [], {"eligible_count": 0, "reviewed_count": 0}

    monkeypatch.setattr("lucid.schedules.execution.execute_scheduled", synthetic)
    async with q.open_async():
        await dispatch.func(timestamp=0)
        await dispatch.func(timestamp=0)
        await q.run_worker_async(queues=ORDINARY_QUEUES, wait=False, concurrency=1)
        async with async_session() as s:
            assert (await s.get(ScheduledAIRun, r["id"])).status == "queued"
        await q.run_worker_async(
            queues=["scheduled-ai-execution"], wait=False, concurrency=1, delete_jobs="never"
        )
    async with async_session() as s:
        result = await s.get(ScheduledAIRun, r["id"])
        assert result.status == "succeeded" and result.attempt == 1
        assert (
            await s.get(ChatMessage, result.assistant_message_id)
        ).content == "No matching records."
        from sqlalchemy import text

        n = await s.scalar(
            text("SELECT count(*) FROM procrastinate_jobs WHERE task_name='run_scheduled_ai'")
        )
        assert n == 1
