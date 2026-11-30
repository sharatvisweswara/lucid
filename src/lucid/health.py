"""Bounded, read-only server diagnostics, independent of request/job DB pools.

Procrastinate owns the durable worker heartbeat; do not invent a second pulse
that could stay healthy after the actual queue consumer has stopped.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import psycopg
from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url

from lucid.config import Settings
from lucid.deployment import _valid_endpoint

PROBE_SECONDS = 2.0
CACHE_SECONDS = 5.0
MAX_MODEL_BYTES = 8 * 1024 * 1024


def component(status: str, code: str, message: str, **metrics: Any) -> dict[str, Any]:
    return {"status": status, "code": code, "message": message, **metrics}


@lru_cache(maxsize=1)
def schema_heads() -> set[str]:
    # Same migration bundle used by lucid-migrate, also shipped in /app.
    bundled = Path(__file__).resolve().parents[2] / "migrations"
    location = bundled if bundled.is_dir() else Path("migrations")
    return set(ScriptDirectory(str(location)).get_heads())


async def database_components(settings: Settings) -> dict[str, dict[str, Any]]:
    result = {
        name: component("blocked", "database_unavailable", "Check DATABASE_URL and Postgres.")
        for name in ("database", "schema", "queue", "worker", "interactive_chat_worker", "sources")
    }
    stage = "database"
    try:
        url = make_url(settings.database_url)
        if url.drivername != "postgresql+psycopg" or not url.host or not url.database:
            raise ValueError
        conninfo = url.set(drivername="postgresql").render_as_string(hide_password=False)
        # Dedicated connection: a saturated application pool cannot starve health.
        # Autocommit SELECTs never retain a transaction during external probes.
        async with asyncio.timeout(PROBE_SECONDS):
            async with await psycopg.AsyncConnection.connect(
                conninfo,
                autocommit=True,
                connect_timeout=2,
                options=(
                    "-c statement_timeout=1500 -c lock_timeout=500 "
                    "-c default_transaction_read_only=on"
                ),
            ) as conn:
                await conn.execute("SELECT 1")
                result["database"] = component("ok", "connected", "Postgres is reachable.")
                for name in ("schema", "queue", "worker", "sources"):
                    result[name] = component(
                        "blocked", "schema_unavailable", "Check schema and migration logs."
                    )
                stage = "schema"
                versions = await (
                    await conn.execute("SELECT version_num FROM alembic_version")
                ).fetchall()
                expected = schema_heads()
                if not expected or {row[0] for row in versions} != expected:
                    result["schema"] = component(
                        "error",
                        "schema_mismatch",
                        "Schema differs from this server; run lucid-migrate "
                        "with the matching release.",
                    )
                    return result
                await conn.execute("SELECT id FROM documents LIMIT 0")
                vector = await (
                    await conn.execute(
                        "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
                    )
                ).fetchone()
                if not vector[0]:
                    raise ValueError
                result["schema"] = component(
                    "ok", "current", "Relational schema matches this server."
                )
                for name in ("queue", "worker", "interactive_chat_worker", "sources"):
                    result[name] = component(
                        "blocked", "probe_incomplete", "Dependency probe incomplete."
                    )
                stage = "queue"
                # Check the queue contract, not only the presence of its jobs table.
                functions = await (
                    await conn.execute("""
                    SELECT to_regprocedure('procrastinate_register_worker_v1()'),
                           to_regprocedure('procrastinate_update_heartbeat_v1(bigint)'),
                           to_regprocedure(
                               'procrastinate_fetch_job_v2(character varying[],bigint)'),
                           to_regprocedure('procrastinate_defer_jobs_v1(procrastinate_job_to_defer_v1[])')
                """)
                ).fetchone()
                if not all(functions):
                    raise ValueError
                # Native registration is immediate; updates continue even at full
                # worker concurrency; graceful shutdown removes the worker row.
                row = await (
                    await conn.execute(
                        """
                    SELECT count(*) FILTER (WHERE
                               last_heartbeat >= now() - %s * interval '1 second'),
                           EXTRACT(epoch FROM now() - max(last_heartbeat))
                    FROM procrastinate_workers
                """,
                        (settings.worker_stale_seconds,),
                    )
                ).fetchone()
                live, age = row
                result["worker"] = component(
                    "ok" if live else "error",
                    "heartbeat_fresh" if live else "worker_missing_or_stale",
                    "Queue worker heartbeat is fresh."
                    if live
                    else "Start/restart lucid-worker; check its logs and database access.",
                    live_workers=live,
                    newest_heartbeat_age_seconds=max(0, round(float(age), 3))
                    if age is not None
                    else None,
                    stale_after_seconds=settings.worker_stale_seconds,
                )
                row = await (
                    await conn.execute(
                        """
                    SELECT count(*) FILTER (WHERE j.status = 'todo'),
                           count(*) FILTER (WHERE j.status = 'todo' AND
                               (j.scheduled_at IS NULL OR j.scheduled_at <= now())),
                           count(*) FILTER (WHERE j.status = 'doing'),
                           count(*) FILTER (WHERE j.status = 'doing' AND
                               (w.id IS NULL OR
                                w.last_heartbeat < now() - %s * interval '1 second')),
                           EXTRACT(epoch FROM now() - min(
                               coalesce(j.scheduled_at, e.deferred_at, now())) FILTER (
                               WHERE j.status = 'todo' AND
                               (j.scheduled_at IS NULL OR j.scheduled_at <= now())))
                    FROM procrastinate_jobs j
                    LEFT JOIN procrastinate_workers w ON w.id = j.worker_id
                    LEFT JOIN LATERAL (
                        SELECT min(at) AS deferred_at FROM procrastinate_events
                        WHERE job_id = j.id AND type = 'deferred'
                    ) e ON j.status = 'todo'
                    WHERE j.status IN ('todo', 'doing')
                """,
                        (settings.worker_stale_seconds,),
                    )
                ).fetchone()
                queued, due, running, orphaned, lag = row
                lag = max(0, round(float(lag), 3)) if lag is not None else 0
                warning = orphaned > 0 or lag > settings.queue_lag_warning_seconds
                result["queue"] = component(
                    "warning" if warning else "ok",
                    "queue_delayed" if warning else "available",
                    "Inspect worker logs, backlog and stalled jobs; do not reset the database."
                    if warning
                    else "Queue schema is available; future scheduled jobs are excluded from lag.",
                    queued_jobs=queued,
                    due_jobs=due,
                    running_jobs=running,
                    orphaned_running_jobs=orphaned,
                    oldest_due_age_seconds=lag,
                    lag_warning_seconds=settings.queue_lag_warning_seconds,
                )
                interactive = await (
                    await conn.execute(
                        """
                        SELECT EXISTS (SELECT FROM pg_stat_activity p
                        JOIN procrastinate_workers w ON
                            p.application_name='lucid-interactive-chat:'||w.id::text
                        WHERE p.datname=current_database()
                        AND w.last_heartbeat>=clock_timestamp() - %s * interval '1 second')
                    """,
                        (settings.worker_stale_seconds,),
                    )
                ).fetchone()
                result["interactive_chat_worker"] = component(
                    "ok" if interactive[0] else "error",
                    "heartbeat_fresh" if interactive[0] else "worker_missing_or_stale",
                    "Interactive chat worker is online."
                    if interactive[0]
                    else "Start the interactive-chat worker to run conversations.",
                )
                stage = "sources"
                row = await (
                    await conn.execute("""
                    SELECT count(*) FILTER (WHERE enabled),
                           count(*) FILTER (WHERE enabled AND consecutive_failures > 0)
                    FROM streams
                """)
                ).fetchone()
                result["sources"] = component(
                    "warning" if row[1] else "ok",
                    "source_failures" if row[1] else "available",
                    "Some enabled sources failed; inspect stream status and connector credentials."
                    if row[1]
                    else "No enabled source failures recorded.",
                    enabled_sources=row[0],
                    failing_sources=row[1],
                )
    except Exception:
        # Neither exception text nor DB responses belong in an operator/public
        # report: URLs, passwords, task args and source content may be present.
        messages = {
            "database": "Check DATABASE_URL, credentials, Postgres and network access.",
            "schema": "Schema unavailable; run lucid-migrate with the matching release.",
            "queue": "Queue schema unavailable; check Procrastinate schema and migration logs.",
            "sources": "Source status unavailable; check schema and database permissions.",
        }
        result[stage] = component("error", f"{stage}_unavailable", messages[stage])
    return result


async def model_components(settings: Settings) -> dict[str, dict[str, Any]]:
    from sqlalchemy.exc import SQLAlchemyError

    from lucid.config import settings as running_settings
    from lucid.db import async_session
    from lucid.model_routing import preferences, resolve_id, selected

    try:
        llm, chat = settings.llm_provider_config, settings.chat_llm_provider_config
        if settings is running_settings:
            async with asyncio.timeout(PROBE_SECONDS), async_session() as session:
                row = await preferences(session)
                if row is not None:
                    if row.global_profile_id:
                        llm = resolve_id(row.global_profile_id)
                    chat = selected("chat", row)
        settings.check_endpoint_key(settings.embedding_base_url, settings.embedding_api_key)
    except (ValueError, SQLAlchemyError, TimeoutError):
        return {
            key: component(
                "error",
                "model_configuration_invalid",
                "Check the model endpoint and credential binding.",
            )
            for key in ("generation", "chat", "embedding")
        }

    targets = {
        "embedding": (
            settings.embedding_base_url,
            settings.embedding_api_key,
            settings.embedding_model,
        ),
        "generation": (llm.base_url, llm.api_key, llm.model),
        "chat": (chat.base_url, chat.api_key, chat.model),
    }
    result = {}
    groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for label, (base, key, model) in targets.items():
        if not _valid_endpoint(base) or not key.strip() or not model.strip():
            result[label] = component(
                "error",
                "model_configuration_invalid",
                "Correct this model's BASE_URL, API_KEY and MODEL configuration.",
            )
        else:
            groups.setdefault((base.rstrip("/"), key), []).append((label, model))

    async def probe(client: httpx.AsyncClient, base: str, key: str, models: list) -> None:
        try:
            async with asyncio.timeout(PROBE_SECONDS):
                # Same GET /models and :latest semantics as deployment.model_errors.
                async with client.stream(
                    "GET", f"{base}/models", headers={"Authorization": f"Bearer {key}"}
                ) as response:
                    response.raise_for_status()
                    data = bytearray()
                    async for part in response.aiter_bytes():
                        data.extend(part)
                        if len(data) > MAX_MODEL_BYTES:
                            raise ValueError
                payload = json.loads(data)
                available = {item["id"] for item in payload["data"]}
                if not all(isinstance(item, str) for item in available):
                    raise ValueError
                for label, model in models:
                    present = model in available or f"{model}:latest" in available
                    result[label] = component(
                        "ok" if present else "error",
                        "available" if present else "model_missing",
                        "Configured model is advertised by GET /models."
                        if present
                        else (
                            "Install the configured model on its server or correct MODEL; "
                            "no download was attempted."
                        ),
                    )
        except Exception:
            for label, _ in models:
                result[label] = component(
                    "error",
                    "model_endpoint_unavailable",
                    "Check model BASE_URL, server, network and API key; GET /models must succeed.",
                )

    async with httpx.AsyncClient(
        timeout=PROBE_SECONDS,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        # At most three independent endpoints; no serialized timeout multiplication.
        await asyncio.gather(
            *(probe(client, base, key, models) for (base, key), models in groups.items())
        )
    return result


class HealthReporter:
    """Per-process single-flight cache limits repeated operator/poller traffic."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._cached: dict[str, Any] | None = None
        self._expires = 0.0
        self._flight: asyncio.Task | None = None

    async def report(self) -> dict[str, Any]:
        if self._cached is not None and time.monotonic() < self._expires:
            return self._cached
        if self._flight is None or self._flight.done():
            self._flight = asyncio.create_task(self._probe())
        # A disconnected poller must not cancel probes shared by other requests.
        return await asyncio.shield(self._flight)

    async def _probe(self) -> dict[str, Any]:
        database, models = await asyncio.gather(
            database_components(self.settings),
            model_components(self.settings),
        )
        components = {**database, **models}
        if self.settings.decision_shadow_enabled:
            count = len(self.settings.decision_shadow_deciders)
            components["decision_model"] = component(
                "warning",
                "shadow_configured" if count else "shadow_no_deciders",
                "Shadow evaluation is configured; inspect ledger reports for inference outcomes."
                if count
                else "Shadow evaluation is enabled without any deciders.",
                mode="shadow",
                configured_deciders=count,
                inference_probed=False,
                affects_admission=False,
            )
        else:
            components["decision_model"] = component(
                "disabled",
                "not_configured",
                "Optional shadow decision evaluation is disabled.",
            )
        required = ("database", "schema", "queue", "worker", "embedding", "generation", "chat")
        ready = all(components[name]["status"] in {"ok", "warning"} for name in required)
        report = {
            "status": "ready" if ready else "not_ready",
            "ready": ready,
            "library_available": all(
                components[name]["status"] == "ok" for name in ("database", "schema")
            ),
            "checked_at": datetime.now(UTC).isoformat(),
            "cache_seconds": CACHE_SECONDS,
            "probe_timeout_seconds": PROBE_SECONDS,
            "components": components,
        }
        self._cached = report
        self._expires = time.monotonic() + CACHE_SECONDS
        return report
