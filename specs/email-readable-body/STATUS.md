# Email Readable Body — Status

Status: complete

## Built

- IMAP acquisition now chooses useful HTML over empty or stubby plain text.
- `hermione ingest eml <file...>` now ingests local RFC822/EML files without
  configuring an email account.
- Email HTML now has a dedicated markdown normalization path.
- Email documents run one LLM cleanup pass before chunking, embedding, summary,
  and entity extraction.
- Pipeline tests that exercise stream ingestion now mock the AI boundary instead
  of calling a live model.

## Verification

- `uv run pytest tests/test_eml_ingest_cli.py tests/test_imap_acquire.py tests/test_normalize.py tests/test_llm.py tests/test_pipeline.py tests/test_hash_gating.py tests/test_mutable_streams.py`
  — 55 passed.
- `task test` — 298 passed.

## Notes

- `task lint` still fails on 17 existing unrelated lint issues in API/chat,
  GitHub, triage, and older tests. The email-change files are no longer the
  source of lint failures.
