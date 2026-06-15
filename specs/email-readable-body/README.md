# Email Readable Body — Fix Plan (Medium)

## Context

Email is already a stream source, but the canonical body often comes from a bad
plain-text part. The fix makes the email reader body useful before the normal
chunk, embed, summarize, and entity pipeline runs.

## Scope

**In:** MIME body selection, local `.eml` ingestion through the CLI, email HTML
markdown normalization, one LLM cleanup pass for email documents, and regression
tests.

**Out:** attachment ingestion, thread grouping, mailbox polling, schema changes,
new UI, and provider-specific APIs.

## Phases

Phase 1: readable email body normalization.

- Goal: store clean markdown as `Document.normalized_content` for email items.
- Steps: add RED tests, implement body scoring and email markdown conversion,
  add LLM cleanup helper, wire it into the email pipeline only.
- Files modified: the files listed in `spec_audit.md`, plus the CLI entry point.
- Tests added: focused unit/integration tests for acquire, normalize, LLM prompt,
  and pipeline behavior.
- Rollback: revert the phase diff.

## TDD plan

- `tests/test_imap_acquire.py`: body selection changes fail before `imap.py` edits.
- `tests/test_normalize.py`: email HTML markdown conversion fails before
  `normalize.py` edits.
- `tests/test_llm.py`: cleanup helper fails before `llm.py` edits.
- `tests/test_pipeline.py`: cleanup wiring fails before `service.py` edits.

## Verification criteria

- New focused tests pass.
- Full test suite passes or any unrelated failures are called out.
- The implementation does not add dependencies or schema changes.
