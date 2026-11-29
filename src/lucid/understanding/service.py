"""Durable stage execution; models run outside application transactions."""

import asyncio
import uuid
from copy import deepcopy
from dataclasses import asdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from lucid.activity.recording import (
    current,
    mark_stage_failed,
    mark_stage_skipped,
    observe,
    outcome,
    processing,
    stage,
)
from lucid.config import settings
from lucid.db import async_session
from lucid.models.knowledge import (
    Document,
    DocumentStatus,
    EvidenceVersion,
    Source,
    Summary,
    UnderstandingRun,
    UnderstandingState,
)
from lucid.understanding.evaluate import evaluate
from lucid.understanding.evidence import SourceEnvelope, fingerprint
from lucid.understanding.registry import REGISTRY, definitions
from lucid.understanding.runtime import LocalRuntime, RuntimeFailure


class StaleInputs(Exception):
    pass


async def model_routes(session, doc):
    from lucid.ingest.policy import is_restricted
    from lucid.model_routing import preferences, selected
    from lucid.models.knowledge import Source

    source = await session.scalar(select(Source.name).where(Source.id == doc.source_id))
    local_only = is_restricted(doc.source_meta, source)
    row = await preferences(session)
    return {
        step: selected(step, row, local_only=local_only)
        for step in (
            "understanding_classification",
            "understanding_extraction",
            "understanding_entities",
            "document_summary",
        )
    }


async def current_policy(session, doc):
    return policy_generation(await model_routes(session, doc))


def stage_generations(routes=None) -> dict:
    from lucid.understanding.entities import REVISION

    stages = {
        "entities": fingerprint(
            {
                "revision": REVISION,
                "model": settings.understanding_extractor_model,
                "endpoint": settings.understanding_base_url,
                "windows": settings.understanding_max_windows,
            }
        ),
        "classification": fingerprint(
            {
                "version": 2,
                "model_view": "url-free-v1",
                "classes": [(spec.id, spec.definition, spec.cutoff) for spec in REGISTRY],
                "classifier": settings.understanding_classifier_model,
                "context": settings.understanding_classifier_context,
                "endpoint": settings.understanding_base_url,
                "windows": settings.understanding_max_windows,
            }
        ),
        "extraction": fingerprint(
            {
                "version": 3,
                "model_view": "url-free-v1",
                "schemas": [
                    {
                        key: value
                        for key, value in asdict(spec).items()
                        if key not in {"summary_focus", "summary_validator"}
                    }
                    for spec in REGISTRY
                ],
                "extractor": settings.understanding_extractor_model,
                "endpoint": settings.understanding_base_url,
                "windows": settings.understanding_max_windows,
            }
        ),
        "summary": fingerprint(
            {
                "version": 3,
                "model_view": "url-free-v1",
                "profiles": [(spec.id, spec.summary_focus) for spec in REGISTRY],
                "validators": [(spec.id, spec.summary_validator) for spec in REGISTRY],
                "summary_model": settings.llm_provider_config.model,
                "summary_endpoint": settings.llm_provider_config.base_url,
            }
        ),
    }

    from lucid.model_routing import native, operator_default, version

    for stage_name, step in (
        ("classification", "understanding_classification"),
        ("extraction", "understanding_extraction"),
        ("entities", "understanding_entities"),
        ("summary", "document_summary"),
    ):
        original = settings.llm_provider_config if step == "document_summary" else native(step)
        cfg = routes[step] if routes is not None else operator_default(step)
        if version(cfg) != version(original):
            stages[stage_name] = fingerprint((stages[stage_name], version(cfg)))
    return stages


def policy_generation(routes=None) -> str:
    return fingerprint(stage_generations(routes))


async def queue_understanding(
    session,
    document_id: uuid.UUID,
    *,
    retry: bool = False,
    requested_stage: str = "all",
    class_ids: list[str] | None = None,
):
    if requested_stage not in {"all", "extraction", "summary", "entities"}:
        raise ValueError("invalid_retry_stage")
    if class_ids is not None and (
        requested_stage != "extraction"
        or not class_ids
        or set(class_ids) - {key for key, spec in definitions().items() if spec.extractable}
    ):
        raise ValueError("invalid_classes")
    if not settings.understanding_enabled:
        return None
    from lucid.understanding.plaid_scope import analysis_queue
    from lucid.workers.pipeline import understand_document_by_id

    await session.flush()
    doc = await session.get(Document, document_id)
    if doc is None or not doc.evidence_generation:
        return None
    routes = await model_routes(session, doc)
    policy = policy_generation(routes)
    await session.execute(
        insert(UnderstandingRun)
        .values(
            id=uuid.uuid4(),
            document_id=document_id,
            evidence_generation=doc.evidence_generation,
            policy_generation=policy,
            status="queued",
            report={},
            attempt=0,
            request_generation=1,
        )
        .on_conflict_do_nothing(
            index_elements=["document_id", "evidence_generation", "policy_generation"]
        )
    )
    run = await session.scalar(
        select(UnderstandingRun)
        .where(
            UnderstandingRun.document_id == document_id,
            UnderstandingRun.evidence_generation == doc.evidence_generation,
            UnderstandingRun.policy_generation == policy,
        )
        .with_for_update()
    )
    if run.status != "queued":
        fresh_running = (
            run.status == "running"
            and run.started_at is not None
            and (datetime.now(UTC) - run.started_at).total_seconds()
            < settings.understanding_run_timeout_seconds + 30
        )
        if not retry or fresh_running:
            return run.id
        run.request_generation += 1
        run.status = "queued"
    if requested_stage in {"extraction", "summary"}:
        expected = stage_generations(routes)
        required = ["classification"] + (["extraction"] if requested_stage == "summary" else [])
        candidates = (
            await session.scalars(
                select(UnderstandingRun)
                .where(
                    UnderstandingRun.document_id == document_id,
                    UnderstandingRun.evidence_generation == doc.evidence_generation,
                )
                .order_by(UnderstandingRun.created_at.desc())
                .limit(10)
            )
        ).all()
        reusable = next(
            (
                candidate.report
                for candidate in candidates
                if candidate.report.get("classification")
                and all(
                    candidate.report.get("stage_generations", {}).get(key) == expected[key]
                    for key in required
                )
            ),
            None,
        )
        if reusable is None:
            raise ValueError("stage_inputs_unavailable")
        run.report = deepcopy(reusable)
    await session.flush()
    connection = await session.connection()
    raw = await connection.get_raw_connection()
    # The job and run become visible together when the caller commits.
    from lucid.workers.streams import _is_duplicate_queueing_lock

    try:
        async with session.begin_nested():
            queue = analysis_queue(run.id)
            await understand_document_by_id.configure(
                **({"queue": queue} if queue else {}),
                connection=raw.driver_connection,
                queueing_lock=f"understanding:{run.id}:{run.request_generation}",
                lock=f"understanding:{document_id}",
            ).defer_async(
                run_id=str(run.id),
                document_id=str(document_id),
                requested_stage=requested_stage,
                request_generation=run.request_generation,
                class_ids=class_ids,
            )
    except Exception as exc:
        if not _is_duplicate_queueing_lock(exc):
            run.status = "failed"
            run.report = {"code": "queue_unavailable"}
    return run.id


async def get_understanding(document_id: uuid.UUID, *, include_raw: bool = False) -> dict | None:
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            return None
        evidence = await session.scalar(
            select(EvidenceVersion).where(
                EvidenceVersion.document_id == document_id,
                EvidenceVersion.generation == doc.evidence_generation,
            )
        )
        run = await session.scalar(
            select(UnderstandingRun)
            .where(
                UnderstandingRun.document_id == document_id,
                UnderstandingRun.evidence_generation == doc.evidence_generation,
            )
            .order_by(UnderstandingRun.created_at.desc(), UnderstandingRun.id.desc())
            .limit(1)
        )
        status = run.status if run else "not_requested"
        if run and run.policy_generation != await current_policy(session, doc):
            status = "stale"
        elif (
            run
            and status == "running"
            and run.started_at
            and (datetime.now(UTC) - run.started_at).total_seconds()
            > settings.understanding_run_timeout_seconds + 30
        ):
            status = "interrupted"
        # A prior policy's classes/objects must not remain current UI results.
        report = deepcopy(run.report) if run and status != "stale" else None
        from lucid.understanding.corrections import effective, project_categories, snapshot

        prior_state = await session.get(UnderstandingState, doc.id)
        prior_revision = prior_state.revision_id if prior_state else None
        new_revision = None
        if report and status not in {"queued", "running"}:
            revision, _ = await snapshot(
                session, doc, report, lineage={"run_id": str(run.id), "attempt": run.attempt}
            )
            new_revision = revision.id
        view = await effective(session, doc)
        if view:
            if new_revision and new_revision != prior_revision:
                await project_categories(session, doc, view)
            report = view.pop("report")
            if run:
                report["summary"] = deepcopy(run.report.get("summary", {}))
            if include_raw:
                view["model_report"] = deepcopy(run.report) if run else None
        if report and not include_raw:
            groups = [report.get("classification", {}), report.get("entities", {})] + list(
                report.get("extraction", {}).values()
            )
            for group in groups:
                for window in group.get("windows", []):
                    window.pop("raw", None)
                    window.pop("verification_raw", None)
        await session.commit()
        return {
            **(view or {}),
            "enabled": settings.understanding_enabled,
            "evidence_generation": doc.evidence_generation,
            "source": evidence.payload if evidence else None,
            "run_id": str(run.id) if run else None,
            "status": status,
            "attempt": run.attempt if run else 0,
            "report": report,
        }


async def retry_understanding(document_id: uuid.UUID, requested_stage: str = "all"):
    prepared = snapshot = None
    async with async_session() as session:
        doc = await session.get(Document, document_id)
        if doc is None or not settings.understanding_enabled:
            return None
        evidence = await session.scalar(
            select(EvidenceVersion.id).where(
                EvidenceVersion.document_id == document_id,
                EvidenceVersion.generation == doc.evidence_generation,
            )
        )
        if evidence is None:
            if requested_stage not in {"all", "entities"}:
                raise ValueError("stage_inputs_unavailable")
            if doc.status in {DocumentStatus.pending, DocumentStatus.processing}:
                raise ValueError("source_processing")
            snapshot = {
                key: getattr(doc, key)
                for key in (
                    "raw_content",
                    "content_type",
                    "source_meta",
                    "canonical_json",
                    "source_id",
                )
            }
            snapshot["source"] = (
                await session.scalar(select(Source.name).where(Source.id == doc.source_id)) or ""
            )
    if snapshot is not None:
        from lucid.ingest.retained import retained_envelope

        try:
            prepared = await asyncio.to_thread(retained_envelope, snapshot)
        except Exception:
            raise ValueError("source_unavailable") from None
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            return None
        if prepared is not None:
            existing = await session.scalar(
                select(EvidenceVersion.id).where(
                    EvidenceVersion.document_id == document_id,
                    EvidenceVersion.generation == doc.evidence_generation,
                )
            )
            if existing is None:
                if doc.status in {DocumentStatus.pending, DocumentStatus.processing} or any(
                    getattr(doc, key) != snapshot[key]
                    for key in (
                        "raw_content",
                        "content_type",
                        "source_meta",
                        "canonical_json",
                        "source_id",
                    )
                ):
                    raise ValueError("source_changed")
                from lucid.ingest.service import store_evidence

                await store_evidence(session, doc, prepared)
        run_id = await queue_understanding(
            session, document_id, retry=True, requested_stage=requested_stage
        )
        await session.commit()
        if run_id is not None:
            run = await session.get(UnderstandingRun, run_id)
            if run.status == "failed" and run.report.get("code") == "queue_unavailable":
                raise RuntimeError("queue_unavailable")
        return run_id


@processing
async def process_understanding(
    run_id: uuid.UUID,
    runtime: LocalRuntime | None = None,
    requested_stage: str = "all",
    request_generation: int | None = None,
    class_ids: list[str] | None = None,
    plaid_scope_profile: str | None = None,
):
    async with async_session() as session:
        run = await session.get(UnderstandingRun, run_id, with_for_update=True)
        if run is None or run.status in {"succeeded", "stale"}:
            outcome(skipped=True)
            return
        if request_generation is not None and run.request_generation != request_generation:
            outcome(skipped=True)
            return
        if plaid_scope_profile is not None:
            from lucid.streams.plaid_scope import require_scope
            from lucid.understanding.plaid_scope import admitted_run

            if settings.plaid_environment != require_scope().environment or not await admitted_run(
                session, run.id, plaid_scope_profile
            ):
                outcome(skipped=True)
                return
        doc = await session.get(Document, run.document_id)
        routes = (
            await model_routes(session, doc)
            if doc is not None and settings.understanding_enabled
            else {}
        )
        if (
            not settings.understanding_enabled
            or doc is None
            or doc.evidence_generation != run.evidence_generation
            or run.policy_generation != policy_generation(routes)
        ):
            run.status = "stale" if settings.understanding_enabled else "disabled"
            await session.commit()
            outcome(skipped=True)
            return
        if (
            run.status == "running"
            and run.started_at
            and (datetime.now(UTC) - run.started_at).total_seconds()
            < settings.understanding_run_timeout_seconds + 30
        ):
            outcome(skipped=True)
            return
        evidence = await session.scalar(
            select(EvidenceVersion).where(
                EvidenceVersion.document_id == doc.id,
                EvidenceVersion.generation == run.evidence_generation,
            )
        )
        if evidence is None:
            run.status = "failed"
            run.report = {"code": "source_evidence_missing"}
            await session.commit()
            outcome(failed=True)
            return
        envelope = SourceEnvelope.from_dict(evidence.payload)
        from lucid.ingest.policy import document_context_is_restricted

        previously_restricted = await document_context_is_restricted(
            [doc.id], session=session, require_clearance=False
        )
        processing_meta = dict(doc.source_meta or {})
        requested_routes = routes.copy()
        previous = deepcopy(run.report)
        fence = run.request_generation
        activity = current.get()
        if activity:
            activity.document_id = str(doc.id)
            activity.document_title = envelope.title
            activity.source_name = envelope.source
        document_id = doc.id
        generation = run.evidence_generation
        run.status, run.started_at = "running", datetime.now(UTC)
        run.attempt += 1
        from lucid.understanding.corrections import effective

        saved = await effective(session, doc)
        routing = saved["report"].get("category_origins", {}) if saved else {}
        routing = {key: key in saved["report"]["selected_classes"] for key in routing}
        correction_version = saved["correction_version"] if saved else 0
        await session.commit()

    report = {"status": "failed"}
    summary = None
    published = False

    async def checkpoint(value):
        nonlocal report
        report = deepcopy(value)
        report["stage_generations"] = stage_generations(requested_routes)
        async with async_session() as session:
            active = await session.get(UnderstandingRun, run_id, with_for_update=True)
            source_doc = await session.get(Document, document_id)
            if (
                active is None
                or active.request_generation != fence
                or source_doc is None
                or source_doc.evidence_generation != generation
                or active.policy_generation != await current_policy(session, source_doc)
            ):
                raise StaleInputs()
            active.report = report
            await session.commit()

    try:
        from lucid.ingest.policy import is_restricted, require_processing_policy
        from lucid.pipeline_models import pipeline_scope

        restricted = (
            previously_restricted
            or is_restricted(processing_meta, envelope.source)
            or "finance" in envelope.declared_classes
        )
        require_processing_policy(
            {"processing_policy": "local_only"} if restricted else processing_meta
        )
        async with asyncio.timeout(settings.understanding_run_timeout_seconds):
            source_runtime = runtime or LocalRuntime(routes=routes, local_only=restricted)
            model_runtime = source_runtime
            if hasattr(source_runtime, "apply_finance_policy") and (
                restricted or requested_stage != "all"
            ):
                await source_runtime.apply_finance_policy(previous, envelope)
            if requested_stage == "entities":
                report = deepcopy(previous) or {
                    "version": 1,
                    "classification": {"status": "not_requested", "labels": {}},
                    "selected_classes": [],
                    "extraction": {},
                    "summary": {"status": "not_requested"},
                }
                report["status"] = "succeeded"
            elif requested_stage == "summary":
                report = previous
                report["status"] = (
                    "succeeded"
                    if report.get("classification", {}).get("status") == "succeeded"
                    and all(
                        item["status"] == "succeeded"
                        for item in report.get("extraction", {}).values()
                    )
                    else "partial"
                )
            else:
                if requested_stage == "extraction":
                    model_runtime = ClassifierReplay(previous, model_runtime)
                report = await evaluate(
                    envelope,
                    model_runtime,
                    on_progress=checkpoint,
                    routing_overrides=routing,
                    only_classes=class_ids,
                )
                if class_ids is not None:
                    for key, result in previous.get("extraction", {}).items():
                        if key not in class_ids:
                            report["extraction"][key] = deepcopy(result)
                if requested_stage == "extraction":
                    report["classification"]["reused"] = True
            if requested_stage not in {"summary", "extraction"}:
                from lucid.understanding.entities import extract_mentions

                report["entities"] = await extract_mentions(
                    envelope.analysis_text,
                    source_runtime,
                    max_windows=settings.understanding_max_windows,
                )
                old_entities = previous.get("entities", {})
                current_entities = report["entities"]
                if (
                    old_entities.get("status") == "succeeded"
                    and not current_entities["mentions"]
                    and any(window["status"] == "failed" for window in current_entities["windows"])
                ):
                    current_entities["mentions"] = deepcopy(old_entities["mentions"])
                    current_entities["retained_previous"] = True
                from lucid.understanding.validation import mention_anchors

                for mention in report["entities"]["mentions"]:
                    mention["support"] = mention_anchors(mention, envelope)
                if report["entities"]["status"] != "succeeded":
                    report["status"] = "partial"
                await checkpoint(report)
            if requested_stage == "extraction" and "entities" in previous:
                report["entities"] = deepcopy(previous["entities"])
            if hasattr(source_runtime, "apply_finance_policy"):
                restricted |= source_runtime.local_only
                routes = {**routes, **source_runtime.routes}
            if requested_stage != "summary":
                if "extractor" in report:
                    report["extractor"]["model"] = routes["understanding_extraction"].model
                report["model_routes"] = {
                    step: {"provider": cfg.name, "model": cfg.model}
                    for step, cfg in routes.items()
                }
            report["stage_generations"] = stage_generations(requested_routes)
            if requested_stage == "entities":
                pass
            elif requested_stage == "extraction":
                report["summary"] = deepcopy(previous.get("summary", {"status": "not_requested"}))
                if report["summary"]["status"] != "succeeded":
                    report["status"] = "partial"
            else:
                async with async_session() as read_session:
                    from lucid.understanding.corrections import snapshot

                    read_doc = await read_session.get(Document, document_id, with_for_update=True)
                    active = await read_session.get(UnderstandingRun, run_id, with_for_update=True)
                    if (
                        read_doc is None
                        or read_doc.evidence_generation != generation
                        or active is None
                        or active.request_generation != fence
                        or active.policy_generation != await current_policy(read_session, read_doc)
                    ):
                        raise StaleInputs()
                    if requested_stage != "summary":
                        await snapshot(
                            read_session, read_doc, report, lineage={"run_id": str(run_id)}
                        )
                    summary_view = await effective(read_session, read_doc)
                    correction_version = summary_view["correction_version"] if summary_view else 0
                    await read_session.commit()
                summary_report = deepcopy(summary_view["report"]) if summary_view else report
                with pipeline_scope(local_only=restricted, routes=routes):
                    summary = await summarize_evidence(envelope, summary_report)
                report["summary"] = summary_report["summary"]
            statuses = [
                report.get("classification", {}).get("status"),
                report.get("entities", {}).get("status"),
                report.get("summary", {}).get("status"),
            ]
            statuses.extend(item.get("status") for item in report.get("extraction", {}).values())
            if any(status not in {None, "not_requested", "succeeded"} for status in statuses):
                report["status"] = "partial"
    except StaleInputs:
        report = {**report, "status": "stale", "code": "inputs_superseded"}
    except asyncio.CancelledError:
        report = {**report, "status": "cancelled", "code": "processing_cancelled"}
        raise
    except TimeoutError:
        report = {**report, "status": "partial", "code": "run_deadline_exceeded"}
    except Exception:
        report = {**report, "status": "failed", "code": "understanding_failed"}
    finally:
        async with async_session() as session:
            doc = await session.get(Document, document_id, with_for_update=True)
            # Serialize the fence check with retries that advance this row.
            # Otherwise a retry could commit between our read and publication.
            run = await session.get(UnderstandingRun, run_id, with_for_update=True)
            if run is not None and run.request_generation == fence:
                stale = (
                    not settings.understanding_enabled
                    or doc is None
                    or doc.evidence_generation != generation
                    or run.policy_generation != await current_policy(session, doc)
                )
                run.status = "stale" if stale else report["status"]
                published = not stale
                if (
                    not stale
                    and requested_stage != "summary"
                    and any(key in report for key in ("classification", "extraction", "entities"))
                ):
                    from lucid.understanding.corrections import effective, project, snapshot

                    await snapshot(
                        session,
                        doc,
                        report,
                        lineage={
                            "run_id": str(run.id),
                            "request_generation": fence,
                            "attempt": run.attempt,
                        },
                    )
                    await project(session, doc, await effective(session, doc))
                run.report, run.finished_at = report, datetime.now(UTC)
                state = await session.get(UnderstandingState, document_id)
                summary_current = not state or state.correction_version == correction_version
                if (
                    not stale
                    and summary_current
                    and summary is not None
                    and (summary.summary or summary.abstract)
                ):
                    row = await session.scalar(
                        select(Summary).where(Summary.document_id == document_id)
                    )
                    if row is None:
                        row = Summary(document_id=document_id)
                        session.add(row)
                    row.summary, row.abstract = summary.summary, summary.abstract
                    row.is_current = True
                    if state:
                        state.summary_stale = False
                await session.commit()
    observe("understanding_runs")
    outcome(
        failed=published and report["status"] == "failed",
        skipped=not published,
        message_key=(
            "understanding_stale"
            if not published
            else "understanding_complete"
            if report["status"] == "succeeded"
            else "understanding_partial"
        ),
    )


class ClassifierReplay:
    """Reuse source/config-matched native observations, not fresh classifier calls."""

    def __init__(self, report: dict, runtime):
        self.report, self.runtime = report, runtime

    async def check_classifier(self):
        mark_stage_skipped()
        return self.report["classifier"].get("metadata", {})

    async def classify(self, state, specs):
        for window in self.report["classification"]["windows"]:
            if window["input_sha256"] == fingerprint(state) and "raw" in window:
                return deepcopy(window["raw"])
        raise RuntimeFailure("cached_classification_unavailable")

    async def extract(self, state, spec):
        return await self.runtime.extract(state, spec)


async def summarize_evidence(envelope: SourceEnvelope, report: dict):
    from lucid.understanding.summaries import summary_input

    summary = None
    registry = definitions()
    profiles = [registry[key].summary_focus for key in report["selected_classes"]]
    # Summary failure and extraction failure are independent outcomes.
    async with stage("summarize"):
        from lucid.llm import summarize

        try:
            text, coverage = summary_input(envelope.analysis_text, report)
            from lucid.understanding.views import model_view

            text = model_view(text).text
            kwargs = {"force": True, "profiles": profiles}
            if report.get("has_user_edits"):
                kwargs["saved_details"] = {
                    "categories": report["selected_classes"],
                    "details": {
                        key: [row["values"] for row in value.get("objects", [])]
                        for key, value in report.get("extraction", {}).items()
                        if key in report["selected_classes"]
                    },
                    "names": [
                        {key: row.get(key) for key in ("name", "type", "role")}
                        for row in report.get("entities", {}).get("mentions", [])
                    ],
                }
            summary = await summarize(text, title=model_view(envelope.title).text, **kwargs)
            if not summary.summary and not summary.abstract:
                raise ValueError("empty_summary")
            from lucid.understanding.class_rules import check_summary

            corrections = check_summary(envelope, report, summary, registry)
            validation = {"status": "not_flagged"}
            if corrections:
                from lucid.llm import SummaryResult

                validation = {
                    "status": "source_fallback",
                    "codes": [code for code, _ in corrections],
                    "rejected_output": {"summary": summary.summary, "abstract": summary.abstract},
                }
                summary = SummaryResult(" ".join(text for _, text in corrections), None)
            report["summary"] = {
                "status": "succeeded",
                "profiles": report["selected_classes"],
                "coverage": coverage,
                "partial": coverage["partial"],
                "validation": validation,
            }
        except Exception:
            mark_stage_failed()
            report["summary"] = {"status": "failed", "code": "summary_unavailable"}
            report["status"] = "partial"
    return summary


async def correct_understanding(document_id: uuid.UUID, request: dict):
    from lucid.understanding.corrections import CorrectionError, effective, save

    # Establish an immutable target for existing completed results, without inference.
    if await get_understanding(document_id) is None:
        return None
    async with async_session() as session:
        doc = await session.get(Document, document_id, with_for_update=True)
        if doc is None:
            return None
        evidence = await session.scalar(
            select(EvidenceVersion).where(
                EvidenceVersion.document_id == doc.id,
                EvidenceVersion.generation == doc.evidence_generation,
            )
        )
        if evidence is None:
            raise CorrectionError("source_unavailable")
        before = await effective(session, doc)
        extract = request.get("extract_added", False)
        if type(extract) is not bool:
            raise CorrectionError("invalid_request")
        from contextlib import suppress

        from lucid.models.knowledge import CorrectionDecision

        existing = None
        with suppress(ValueError, TypeError):
            if not isinstance(request.get("idempotency_key"), str):
                raise ValueError()
            existing = await session.scalar(
                select(CorrectionDecision.id).where(
                    CorrectionDecision.document_id == doc.id,
                    CorrectionDecision.idempotency_key
                    == uuid.UUID(request.get("idempotency_key", "")),
                )
            )
        if extract and not existing:
            active = await session.scalar(
                select(UnderstandingRun.id)
                .where(
                    UnderstandingRun.document_id == doc.id,
                    UnderstandingRun.status.in_(["queued", "running"]),
                )
                .limit(1)
            )
            if active:
                raise CorrectionError("analysis_busy")
        result = await save(session, doc, SourceEnvelope.from_dict(evidence.payload), request)
        if extract and not result.pop("replayed", False):
            added = set(result["report"]["selected_classes"]) - set(
                before["report"]["selected_classes"]
            )
            class_ids = sorted(key for key in added if definitions()[key].extractable)
            if not class_ids:
                raise CorrectionError("no_added_classes")
            run_id = await queue_understanding(
                session, doc.id, retry=True, requested_stage="extraction", class_ids=class_ids
            )
            run = await session.get(UnderstandingRun, run_id) if run_id else None
            if run is None or run.report.get("code") == "queue_unavailable":
                raise CorrectionError("queue_unavailable")
            result["queued"] = True
        await session.commit()
        return result
