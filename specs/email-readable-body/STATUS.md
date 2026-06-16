# Email Readable Body — Status

Status: complete

## Built

- IMAP acquisition now chooses useful HTML over empty or stubby plain text.
- `hermione ingest eml <file...>` now ingests local RFC822/EML files without
  configuring an email account.
- Email HTML now has a dedicated markdown normalization path.
- Email HTML normalization strips hidden preheaders, Outlook/MSO conditional
  comment scaffolding, retail navigation, footer boilerplate, and common
  tracking redirects before the LLM cleanup pass. It also repairs common
  email-rendering artifacts such as split currency spans and missing spaces
  before totals.
- Email documents run one LLM cleanup pass before chunking, embedding, summary,
  and entity extraction. Empty model cleanup responses fall back to the
  deterministic email markdown, and empty summary responses fall back to the
  document text instead of storing a blank summary.
- Email documents now request a one-sentence summary even when the cleaned body
  is shorter than the general document summarization threshold. Abstracts still
  remain limited to long documents.
- Amazon email cleanup now handles more template artifacts found in sampled
  exports: inline split-cent prices such as `$879`, fused order-status text,
  tracking/feedback links, and recommendation/list sections.
- LLM parse and empty-response failures now log model/host metadata, prompt and
  input sizes, choice count, finish reason, response size, and a bounded response
  preview so local model failures can be diagnosed.
- The default local LLM is now `llama3.2:3b` after a local Ollama PoC showed
  `qwen3.5:4b` exhausting its output budget with empty responses on email
  cleanup, summary, and entity extraction.
- PDF, DOC, and DOCX email attachments are ingested as normal documents, tagged
  with parent-email metadata, and linked to the parent email with `attachment`
  links.
- `hermione ingest eml <file...>` now reports an attachment count for each local
  test import and automatically renders the ingested document details on success.
- Pipeline tests that exercise stream ingestion now mock the AI boundary instead
  of calling a live model.

## Verification

- `uv run pytest tests/test_eml_ingest_cli.py tests/test_imap_acquire.py tests/test_normalize.py tests/test_llm.py tests/test_pipeline.py tests/test_hash_gating.py tests/test_mutable_streams.py`
  — 55 passed for the readable-body phase.
- `uv run pytest tests/test_eml_ingest_cli.py tests/test_imap_acquire.py tests/test_normalize.py tests/test_llm.py tests/test_pipeline.py tests/test_stream_service.py tests/test_hash_gating.py tests/test_mutable_streams.py`
  — 68 passed after adding attachment coverage.
- `uv run pytest tests/test_imap_acquire.py tests/test_eml_ingest_cli.py tests/test_stream_service.py tests/test_stream_workers.py`
  — 38 passed after rebasing onto `main`.
- `uv run pytest tests/test_normalize.py tests/test_eml_ingest_cli.py tests/test_pipeline.py tests/test_imap_acquire.py tests/test_stream_service.py tests/test_stream_workers.py`
  — 58 passed after adding deterministic email-noise cleanup.
- `uv run pytest tests/test_llm.py tests/test_normalize.py`
  — 22 passed after adding empty-cleanup fallback coverage.
- `uv run pytest tests/test_llm.py` — 12 passed after adding LLM failure
  diagnostics.
- `task lint` — passed after rebasing onto `main`.
- `uv run pytest tests/test_normalize.py tests/test_llm.py`
  — 29 passed after adding currency and summary fallback regressions.
- `uv run pytest tests/test_eml_ingest_cli.py` — 4 passed after adding automatic
  document display for successful local EML imports.
- `task test` — 313 passed.
- Local Ollama PoC on Amazon EML `11888.eml`:
  - `qwen3.5:4b` with the app `/no_think` prefix: 0/3 passed, all empty
    `finish_reason=length`.
  - `qwen3.5:4b` with OpenAI-compatible `think: false`: 0/3 passed, all empty
    `finish_reason=length`.
  - `gemma3:4b`: 3/3 passed.
  - `gemma4:12b-mlx`: stopped after no cleanup response within 150 seconds.
  - `llama3.2:3b`: 3/3 passed; selected as the default local LLM.
- `uv run hermione ingest eml /Users/sharat/Projects/order-data-extractor/data/amazon-emails/11888.eml`
  — verified automatic show output includes a summary for the short cleaned
  email body and keeps abstract empty.
- Sampled additional Amazon exports with the ingest CLI:
  `13370.eml`, `14587.eml`, `16892.eml`, `19050.eml`, `21616.eml`,
  and `22970.eml`. Follow-up runs verified corrected split-cent prices and
  removal of tracking/feedback prompt blocks from delivery emails.
