"""Domain operations for one owned schedule definition and its durable occurrences."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, text, tuple_

from lucid.api.errors import APIError
from lucid.db import async_session
from lucid.models.knowledge import (
    AISchedule,
    AIScheduleRevision,
    ScheduledAIAttempt,
    ScheduledAIRun,
    Stream,
)
from lucid.schedules import calendar, evidence
from lucid.schedules.activity import emit_run_activity
from lucid.schedules.schemas import Definition, account_ref
from lucid.streams.plaid_display import selected_accounts
from lucid.understanding.evidence import fingerprint

ACTIVE = ("running", "queued")


def fail(code, message, status=409):
    raise APIError(code, message, status)


def get_now():
    return datetime.now(UTC)


def source_view(stream):
    plaid = stream.kind.value == "plaid"
    accounts = (
        zip((stream.config or {}).get("account_ids", []), selected_accounts(stream), strict=True)
        if plaid
        else ()
    )
    return dict(
        id=str(stream.id),
        title=stream.title or stream.kind.value.title(),
        kind=stream.kind.value,
        enabled=stream.enabled,
        last_success_at=stream.last_success_at,
        local_only=stream.kind.value in ("privacy", "plaid"),
        accounts=[
            {"id": account_ref(stream.id, key), "name": item["name"]} for key, item in accounts
        ],
    )


async def sources():
    async with async_session() as s:
        return [
            source_view(row)
            for row in await s.scalars(select(Stream).order_by(Stream.title, Stream.id))
        ]


async def definition_snapshot(s, body, previous=None):
    from lucid.model_routing import new_general_profile, resolve_snapshot

    spec = body.model_dump(mode="json")
    calendar.upcoming(body.cron, body.timezone, get_now())
    try:
        if body.profile_id == "default":
            from lucid.model_routing import pinned, resolve_step

            profile = pinned(await resolve_step("schedules", session=s))
        elif previous and previous.get("profile_id") == body.profile_id:
            profile = previous["profile"]
            resolve_snapshot(profile)
        else:
            profile = await new_general_profile(body.profile_id)
    except ValueError:
        fail("profile_unavailable", "Choose a configured chat model.", 422)
    # Hosted permission is explicit and applies only to a positively cleared, nonfinancial
    # projection. The ordinary restrict-to-local check remains mandatory on the resolved scope.
    scope = await evidence.automatic_scope(s, hosted=not profile["local"])
    restricted = await evidence.check_access(s, {"scope": scope}, None)
    if not profile["local"] and (restricted or not body.allow_hosted):
        fail("local_model_required", "Choose a local model or opt into hosted inference.", 422)
    return {**spec, "profile": profile}


def view(schedule):
    definition = {k: v for k, v in schedule.definition.items() if k not in {"profile", "scope"}}
    return {
        **definition,
        "id": schedule.id,
        "revision": schedule.revision,
        "archived": schedule.archived,
        "enabled": schedule.enabled,
        "next_due_at": schedule.next_due_at,
    }


async def one_schedule(s, id, lock=False):
    q = select(AISchedule).where(AISchedule.id == id)
    row = await s.scalar(q.with_for_update() if lock else q)
    if row is None:
        fail("not_found", "Schedule not found.", 404)
    return row


async def save(body: Definition, id=None, expected=None):
    async with async_session() as s, s.begin():
        if id is None:
            row = AISchedule(id=uuid4(), enabled=True, archived=False, revision=1)
        else:
            row = await one_schedule(s, id, True)
            if row.archived:
                fail("schedule_archived", "This schedule is archived.")
            if expected is not None and row.revision != expected:
                fail("revision_conflict", "The schedule changed. Reload before editing.")
            row.revision += 1
        snapshot = await definition_snapshot(s, body, row.definition)
        row.definition = snapshot
        s.add(row)
        row.next_due_at = (
            calendar.upcoming(body.cron, body.timezone, get_now())[0] if row.enabled else None
        )
        await s.flush()
        s.add(AIScheduleRevision(schedule_id=row.id, revision=row.revision, definition=snapshot))
        return view(row)


async def set_state(id, state):
    async with async_session() as s, s.begin():
        row = await one_schedule(s, id, True)
        if row.archived and state != "archive":
            fail("schedule_archived", "This schedule is archived.")
        enabled = state == "resume"
        if enabled and not row.enabled:
            row.next_due_at = calendar.upcoming(
                row.definition["cron"], row.definition["timezone"], get_now()
            )[0]
        if not enabled:
            row.next_due_at = None
        row.archived = state == "archive"
        row.enabled = enabled
        return view(row)


def run_view(r):
    return dict(
        id=r.id,
        schedule_id=r.schedule_id,
        revision=r.revision,
        name=r.snapshot["name"],
        trigger=r.trigger,
        status=r.status,
        scheduled_for=r.scheduled_for,
        window_start=r.window_start,
        window_end=r.window_end,
        timezone=r.snapshot["timezone"],
        profile_id=r.snapshot["profile_id"],
        model_label=r.snapshot["profile"]["label"],
        model=r.snapshot["profile"]["model"],
        conversation_id=r.conversation_id,
        turn_id=r.turn_id,
        assistant_message_id=r.assistant_message_id,
        coverage=r.coverage or {},
        error_code=r.error_code,
        attempt=r.attempt,
        created_at=r.created_at,
    )


async def new_run(
    s, snapshot, when, trigger, *, schedule=None, key=None, digest=None, skipped=None
):
    from lucid.chat.turns import create_scheduled_turn

    # A changed default is resolved once per new run. Retries and continuations use the
    # stored snapshot and never pass through this step. A hosted model may only get the
    # nonfinancial projection and must have an explicit saved hosted-processing opt-in.
    if snapshot["profile_id"] == "default":
        from lucid.model_routing import pinned, resolve_step

        try:
            cfg = await resolve_step(
                "schedules", session=s, local_only=not snapshot.get("allow_hosted")
            )
            choice = pinned(cfg)
            snapshot = {**snapshot, "profile_id": choice["id"], "profile": choice}
        except ValueError:
            skipped = {**(skipped or {}), "reason": "model_configuration_changed"}
    # Enforce admission on the *actual pinned roster and model* immediately before persisting.
    scope = await evidence.automatic_scope(s, hosted=not snapshot["profile"]["local"])
    restricted = await evidence.check_access(s, {"scope": scope}, None)
    if not snapshot["profile"]["local"] and (restricted or not snapshot.get("allow_hosted")):
        fail("local_model_required", "Private sources require a local model.", 422)
    snapshot = {**snapshot, "scope": scope}
    id = uuid4()
    start, end = calendar.bounds(when, snapshot["timezone"], snapshot["window"])
    r = ScheduledAIRun(
        id=id,
        schedule_id=schedule.id if schedule else None,
        revision=schedule.revision if schedule else None,
        trigger=trigger,
        scheduled_for=when,
        window_start=start,
        window_end=end,
        snapshot={**snapshot, "read_protocol": 2},
        request_key=key,
        request_hash=digest,
        status="skipped" if skipped else "queued",
        coverage=skipped or {},
        attempt=0,
    )
    if skipped is None:
        turn = await create_scheduled_turn(
            s,
            content=snapshot["prompt"],
            idempotency_key=f"scheduled-run/{id}",
            title=snapshot["name"],
            model_profile=snapshot["profile"],
        )
        r.conversation_id = turn.conversation_id
        r.turn_id = turn.id
        r.assistant_message_id = turn.assistant_message_id
        r.attempt = 1
    s.add(r)
    await s.flush()
    if not skipped:
        s.add(ScheduledAIAttempt(run_id=id, number=1, status="queued"))
    await emit_run_activity(s, r, r.status)
    return r


async def active(s, id):
    return await s.scalar(
        select(ScheduledAIRun.id)
        .where(ScheduledAIRun.schedule_id == id, ScheduledAIRun.status.in_(ACTIVE))
        .limit(1)
    )


def valid_key(key):
    if not key or not key.strip() or len(key) > 128:
        fail("invalid_key", "Supply an Idempotency-Key of 1–128 characters.", 422)
    return key.strip()


async def manual(key, *, schedule_id=None, draft=None):
    key = valid_key(key)
    digest = fingerprint(
        {
            "schedule": str(schedule_id) if schedule_id else None,
            "draft": draft.model_dump(mode="json") if draft else None,
        }
    )
    async with async_session() as s, s.begin():
        await s.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,21931))"), {"key": key}
        )
        existing = await s.scalar(select(ScheduledAIRun).where(ScheduledAIRun.request_key == key))
        if existing is not None:
            valid_digests = {digest}
            if draft is not None and draft.scope is not None:
                # An older client may resend a pre-upgrade test request using the same key.
                prior = {
                    **draft.model_dump(mode="json"),
                    "scope": draft.scope.model_dump(mode="json"),
                }
                valid_digests.add(fingerprint({"schedule": None, "draft": prior}))
            if existing.request_hash not in valid_digests:
                fail("key_conflict", "That request key already identifies another run.")
            return run_view(existing)
        schedule = await one_schedule(s, schedule_id, True) if schedule_id else None
        if schedule and (schedule.archived or await active(s, schedule_id)):
            fail("schedule_busy", "Schedule is archived or already has active work.")
        snapshot = schedule.definition if schedule else await definition_snapshot(s, draft)
        r = await new_run(
            s,
            snapshot,
            get_now(),
            "manual" if schedule else "test",
            schedule=schedule,
            key=key,
            digest=digest,
        )
        return run_view(r)


async def tick(now=None):
    now = now or get_now()
    async with async_session() as s, s.begin():
        blocked = (
            select(ScheduledAIRun.id)
            .where(ScheduledAIRun.schedule_id == AISchedule.id, ScheduledAIRun.status.in_(ACTIVE))
            .exists()
        )
        rows = await s.scalars(
            select(AISchedule)
            .where(AISchedule.enabled, AISchedule.next_due_at <= now, ~blocked)
            .order_by(AISchedule.next_due_at, AISchedule.id)
            .limit(25)
            .with_for_update(skip_locked=True)
        )
        for schedule in rows:
            spec = schedule.definition
            first = schedule.next_due_at
            # Bound catch-up work per tick even after a multi-year restore.
            horizon = min(now, first + timedelta(days=366))
            count, last, prior = calendar.due_range(spec["cron"], spec["timezone"], first, horizon)
            if not count:
                continue
            launch = last >= now - timedelta(hours=24) and horizon == now
            skipped = count - int(launch)
            if skipped:
                await new_run(
                    s,
                    spec,
                    first,
                    "scheduled",
                    schedule=schedule,
                    skipped=dict(
                        skipped_count=skipped,
                        first_due_at=first.isoformat(),
                        last_due_at=(prior if launch else last).isoformat(),
                    ),
                )
            if launch:
                await new_run(s, spec, last, "scheduled", schedule=schedule)
            schedule.next_due_at = calendar.upcoming(spec["cron"], spec["timezone"], horizon)[0]


async def get_run(s, id, lock=False):
    q = select(ScheduledAIRun).where(ScheduledAIRun.id == id)
    r = await s.scalar(q.with_for_update() if lock else q)
    if r is None:
        fail("not_found", "Run not found.", 404)
    return r


async def history(schedule_id, limit, before):
    async with async_session() as s:
        q = select(ScheduledAIRun)
        if schedule_id:
            q = q.where(ScheduledAIRun.schedule_id == schedule_id)
        if before:
            try:
                dt, key = before.split("|")
                instant = datetime.fromisoformat(dt)
                if not instant.tzinfo:
                    raise ValueError
                q = q.where(
                    tuple_(ScheduledAIRun.created_at, ScheduledAIRun.id) < (instant, UUID(key))
                )
            except (ValueError, TypeError):
                fail("invalid_cursor", "Invalid history cursor.", 422)
        rows = list(
            await s.scalars(
                q.order_by(ScheduledAIRun.created_at.desc(), ScheduledAIRun.id.desc()).limit(
                    limit + 1
                )
            )
        )
        items = rows[:limit]
        return {
            "items": [run_view(r) for r in items],
            "next_cursor": f"{items[-1].created_at.isoformat()}|{items[-1].id}"
            if len(rows) > limit
            else None,
        }
