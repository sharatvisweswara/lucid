# Email Readable Body — Spec Audit (Medium)

## What broke / what needs to change

Email acquisition prefers `text/plain`, but many modern messages either omit it
or include only a stub/plain dump that is less useful than the HTML body. The
pipeline then chunks and summarizes noisy content, including confidentiality
footers and tracking-heavy links.

## Fix approach

Choose the most readable MIME body, not the first plain body. Convert email HTML
to simple markdown with an email-specific normalizer, then run one existing LLM
cleanup pass before chunking and summarization. This keeps the product model
simple: every email still becomes one canonical readable document body.

## Files in scope

- `src/hermione/ingest/streams/imap.py` — choose useful HTML over weak plain text and store body-source metadata.
- `src/hermione/ingest/normalize.py` — add email-specific HTML-to-markdown normalization.
- `src/hermione/ingest/service.py` — call email cleanup before chunking.
- `src/hermione/llm.py` — add the cleanup prompt.
- `tests/test_imap_acquire.py`, `tests/test_normalize.py`, `tests/test_pipeline.py`, `tests/test_llm.py` — regression coverage.

## Rollback

Revert these files. Existing raw RFC822 polling and stream cursors are untouched,
so rollback only changes future normalization behavior.

## Test plan

- HTML-only and weak-plain emails produce useful HTML-derived markdown.
- Strong plain text still wins over HTML.
- Email pipeline stores the LLM-cleaned markdown before chunking/summarizing.
- Non-email documents do not call the email cleanup pass.

## Open questions

- [INFORMATIONAL] Exact cleanup quality depends on the configured local model.
  The implementation constrains this with a conservative prompt and falls back
  to the uncleaned markdown if the cleanup call fails or returns empty content.
