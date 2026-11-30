"""Admit automatic Plaid analysis only from the capture call and its durable evidence."""

from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import text

from lucid.config import settings
from lucid.streams.plaid_scope import require_scope, selected_scope

_automatic = ContextVar("automatic_plaid_analysis_queue_prefix", default=None)


@contextmanager
def capture_analysis(stream):
    scope = selected_scope()
    active = (
        scope
        and settings.plaid_environment == scope.environment
        and stream.kind.value == "plaid"
        and (stream.config or {}).get("environment") == scope.environment
    )
    token = _automatic.set(scope.analysis_prefix if active else None)
    try:
        yield
    finally:
        _automatic.reset(token)


def analysis_queue(run_id):
    prefix = _automatic.get()
    return f"{prefix}{run_id.hex}" if prefix else None


# Both stream identity and the normalized transaction observation must still bind
# to this exact document. A brand-new capture may not have bound its row yet.
PROVENANCE = """
    (d.status='ready' OR d.ingestion_understanding_run_id=u.id)
    AND d.evidence_generation=u.evidence_generation AND d.source_meta->>'provider'='plaid'
    AND d.source_meta->>'processing_policy'='local_only'
    AND so.name='plaid' AND s.kind::text='plaid'
    AND s.config->>'environment'=:environment AND s.config->>'profile'=:profile
    AND (:environment!='production' OR
        s.url='plaid:production:'||:profile||':'||(s.config->>'item_id'))
    AND EXISTS (SELECT 1 FROM evidence_versions ev
        WHERE ev.document_id=d.id AND ev.generation=u.evidence_generation
          AND ((ev.payload->'coverage'->>'plaid_environment'=:environment
                AND ev.payload->'coverage'->>'plaid_profile'=:profile)
               OR (:environment='sandbox' AND NOT (ev.payload->'coverage' ? 'plaid_environment')
                   AND NOT (ev.payload->'coverage' ? 'plaid_profile'))))
    AND EXISTS (SELECT 1 FROM source_observations o WHERE o.document_id=d.id
        AND o.stream_id=s.id AND o.record_type='transaction' AND o.external_id=d.external_id
        AND o.id::text=d.source_meta->>'source_observation_id')
"""
SOURCE = """
    JOIN documents d ON d.id=u.document_id JOIN sources so ON so.id=d.source_id
    JOIN streams s ON s.id=d.stream_id
"""


async def admitted_run(session, run_id, profile):
    return await session.scalar(
        text(f"""
        SELECT EXISTS (SELECT 1 FROM understanding_runs u {SOURCE}
        WHERE u.id=:id AND {PROVENANCE})
    """),
        {"id": run_id, "profile": profile, "environment": require_scope().environment},
    )
