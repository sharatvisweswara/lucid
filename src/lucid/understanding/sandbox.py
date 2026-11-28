"""Admit automatic Plaid Sandbox analysis only from the capture call and its durable evidence."""

import os
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import text

from lucid.config import settings

_automatic = ContextVar("automatic_plaid_sandbox_analysis", default=False)


@contextmanager
def capture_analysis(stream):
    active = (
        os.getenv("LUCID_PLAID_SANDBOX_WORKER") == "1"
        and settings.plaid_environment == "sandbox"
        and stream.kind.value == "plaid"
        and (stream.config or {}).get("environment") == "sandbox"
    )
    token = _automatic.set(active)
    try:
        yield
    finally:
        _automatic.reset(token)


def analysis_queue(run_id):
    return f"usb-{run_id.hex}" if _automatic.get() else None


# Both stream identity and the normalized transaction observation must still bind
# to this exact document. A brand-new capture may not have bound its row yet.
PROVENANCE = """
    d.status='ready' AND d.source_meta->>'provider'='plaid'
    AND d.source_meta->>'processing_policy'='local_only'
    AND so.name='plaid' AND s.kind::text='plaid'
    AND s.config->>'environment'='sandbox' AND s.config->>'profile'=:profile
    AND EXISTS (SELECT 1 FROM source_observations o WHERE o.document_id=d.id
        AND o.stream_id=s.id AND o.record_type='transaction'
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
        {"id": run_id, "profile": profile},
    )
