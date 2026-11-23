"""Prepare one requested analysis from retained source, without refetch or modeling."""

from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.normalize import NormalizedDocument, normalize
from hermione.understanding.evidence import build_envelope


def retained_envelope(snapshot: dict):
    raw, content_type = snapshot["raw_content"], snapshot["content_type"]
    if not raw or snapshot["source"] == "slack":
        # Older Slack captures retained a generated summary, not its messages.
        raise ValueError("source_unavailable")
    meta = snapshot["source_meta"] or {}
    if snapshot["source"] == "email":
        from hermione.ingest.streams.imap import retained_email_content

        acquired, normalized = retained_email_content(raw, content_type, meta)
    else:
        if content_type in {"text/plain", "text/markdown", "text/x-note"}:
            text = raw.decode("utf-8", errors="strict")
            normalized = NormalizedDocument(text, None)
        elif content_type in {"text/html", "application/xhtml+xml"}:
            normalized = normalize(raw, content_type)
        elif snapshot["canonical_json"]:
            from docling_core.types.doc import DoclingDocument

            canonical = snapshot["canonical_json"]
            parsed = DoclingDocument.model_validate(canonical)
            normalized = NormalizedDocument(parsed.export_to_markdown(), canonical)
        else:
            raise ValueError("source_unavailable")
        structured = {
            key: meta[key]
            for key in ("filename", "url")
            if isinstance(meta.get(key), str) and meta[key]
        }
        acquired = AcquiredContent(
            raw,
            content_type,
            structured.get("filename") or normalized.extracted_title or "",
            meta={},
            structured=structured,
            coverage={
                "body": "retained_original_content",
                "structured_fields": "limited_retained_metadata",
            },
        )
    if not normalized.markdown.strip() and not acquired.structured:
        raise ValueError("source_unavailable")
    return build_envelope(acquired, normalized, source=snapshot["source"])
