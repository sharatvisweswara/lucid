# Email Readable Body — Status

Status: complete

## Built

- IMAP acquisition now chooses useful HTML over empty or stubby plain text.
- `hermione ingest eml <file...>` now ingests local RFC822/EML files without
  configuring an email account.
- Email HTML now has a dedicated markdown normalization path.
- Email documents run one LLM cleanup pass before chunking, embedding, summary,
  and entity extraction.
- PDF, DOC, and DOCX email attachments are ingested as normal documents, tagged
  with parent-email metadata, and linked to the parent email with `attachment`
  links.
- `hermione ingest eml <file...>` now reports an attachment count for each local
  test import.
- Pipeline tests that exercise stream ingestion now mock the AI boundary instead
  of calling a live model.

## Verification

- `uv run pytest tests/test_eml_ingest_cli.py tests/test_imap_acquire.py tests/test_normalize.py tests/test_llm.py tests/test_pipeline.py tests/test_hash_gating.py tests/test_mutable_streams.py`
  — 55 passed for the readable-body phase.
- `uv run pytest tests/test_eml_ingest_cli.py tests/test_imap_acquire.py tests/test_normalize.py tests/test_llm.py tests/test_pipeline.py tests/test_stream_service.py tests/test_hash_gating.py tests/test_mutable_streams.py`
  — 68 passed after adding attachment coverage.
- `uv run pytest tests/test_imap_acquire.py tests/test_eml_ingest_cli.py tests/test_stream_service.py tests/test_stream_workers.py`
  — 38 passed after rebasing onto `main`.
- `task lint` — passed after rebasing onto `main`.
- `task test` — 301 passed.
