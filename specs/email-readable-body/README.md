# Email Readable Body — Fix Plan (Medium)

## Context

Email is already a stream source, but the canonical body often comes from a bad
plain-text part. The fix makes the email reader body useful before the normal
chunk, embed, summarize, and entity pipeline runs.

## Scope

**In:** MIME body selection, local `.eml` ingestion through the CLI, email HTML
markdown normalization, one LLM cleanup pass for email documents, supported
attachment ingestion as linked documents, and regression tests.

**Out:** thread grouping, mailbox polling behavior changes, schema changes, new
UI, and provider-specific APIs.

## Phases

Phase 1: readable email body normalization.

- Goal: store clean markdown as `Document.normalized_content` for email items.
- Steps: add RED tests, implement body scoring and email markdown conversion,
  add LLM cleanup helper, wire it into the email pipeline only.
- Files modified: the files listed in `spec_audit.md`, plus the CLI entry point.
- Tests added: focused unit/integration tests for acquire, normalize, LLM prompt,
  and pipeline behavior.
- Rollback: revert the phase diff.

Phase 2: attachment ingestion.

- Goal: make useful email attachments searchable without adding an attachment
  subsystem.
- Steps: extract supported PDF/DOC/DOCX MIME attachments, ingest each through the
  normal document pipeline, tag it with parent-email metadata, and create an
  `attachment` link from the email document to the attachment document.
- Files modified: ingest service, stream service, stream worker, CLI table, and
  focused tests.
- Rollback: revert the phase diff; no schema migration is involved.

## TDD plan

- `tests/test_imap_acquire.py`: body selection changes fail before `imap.py` edits.
- `tests/test_normalize.py`: email HTML markdown conversion fails before
  `normalize.py` edits.
- `tests/test_llm.py`: cleanup helper fails before `llm.py` edits.
- `tests/test_pipeline.py`: cleanup wiring fails before `service.py` edits.
- `tests/test_eml_ingest_cli.py`: attachment ingestion/linking fails before
  `service.py` edits.
- `tests/test_stream_service.py` and `tests/test_stream_workers.py`: stream and
  worker attachment handoff fails before wiring edits.

## Verification criteria

- New focused tests pass.
- Full test suite passes or any unrelated failures are called out.
- The implementation does not add dependencies or schema changes.
