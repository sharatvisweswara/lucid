# Processing pipeline

## Overview

Content is acquired and normalized, source evidence is retained, and text is
chunked and embedded. Lucid then queues required Understanding. Capture and
indexing can finish before analysis, but the document remains `processing` until
a complete current-evidence Understanding report and current summary are
published. A failed or partial required analysis leaves the document `failed`.

```mermaid
flowchart TD
    A([Source item]) --> B[Acquire and capture evidence]
    B --> C[Normalize, chunk and embed]
    C --> D[Queue required Understanding]
    D --> E[Classify, extract applicable objects, identify entities and summarize]
    E --> F{Complete current report and summary?}
    F -->|yes| G[Publish and mark ready]
    F -->|no| H[Mark failed; inspect and retry]
```

Provider polling and document processing are separate. A successful fetch or
poll does not establish that every captured document is ready.

## Stages

### 1. Acquire

**Module:** `lucid.ingest.acquire`

Fetches raw bytes and attaches content type and provenance metadata.

| Input type | Function | Output |
|---|---|---|
| URL | `acquire_url(url)` | HTTP response bytes, content-type from header |
| Local file | `acquire_file(path)` | File bytes, content-type from extension map |
| Note | `acquire_note(text)` | Empty bytes, `content_type="text/x-note"` |

All three return an `AcquiredContent(raw_bytes, content_type, title, meta)` dataclass.

### 2. Normalize

**Module:** `lucid.ingest.normalize`<br>
**Status:** Docling integration is complete for files; trafilatura is kept for HTML/URLs.

Converts raw bytes into a `NormalizedDocument(markdown, canonical_json)`.

| Content type | Parser | canonical_json |
|---|---|---|
| `text/x-note` | None — text passed through as-is | `None` |
| `text/html` / `application/xhtml+xml` | trafilatura (`extract()` with fallback) | `None` |
| `text/plain`, `text/markdown` | Docling `DocumentConverter` via temp file | dict from `doc.export_to_dict()` |
| `application/pdf`, DOCX, XLSX | Docling `DocumentConverter` via temp file | dict from `doc.export_to_dict()` |

After parsing, `_clean_text()` strips citation markers (`[1]`, `[[2]]`, `[edit]`), collapses excess whitespace and blank lines from the markdown output.

Notes bypass Docling entirely — there's no structured document to convert. URLs use trafilatura because it's better at stripping navigation, ads, and other noise from arbitrary web pages than a general-purpose document converter.

**Stored on `documents`:** `normalized_content` (markdown), `canonical_json` (Docling dict or null), `raw_content` (original bytes).

### 3. Chunk

**Module:** `lucid.ingest.chunk`

Splits the normalized content into overlapping segments for embedding. The path depends on whether a `canonical_json` is available.

**Structure-aware path — `chunk_document(doc_dict)`:**  
Reconstructs a `DoclingDocument` from the stored dict and runs Docling's `HybridChunker`. Each chunk carries heading hierarchy (`section_path`), item type (`chunk_type`: paragraph, table, list, etc.), and page number when available.

**Fallback path — `chunk_text(text, size=1500, overlap=200)`:**  
Used for notes and any content that produced no canonical JSON. Splits by paragraphs, then sentences, then words. No structural metadata.

Both paths return `list[ChunkWithMeta]` with fields: `text`, `section_path`, `chunk_type`, `page`, `meta`.

### 4. Embed

**Module:** `lucid.embed`

Calls an OpenAI-compatible embeddings endpoint (default: Ollama) for each chunk text, one at a time. Batching is avoided because Ollama rejects multi-item inputs that individually fit the context window.

```
embed_texts(texts) -> list[list[float]]
```

The embedding model and base URL are set via `settings.embedding_model` and `settings.embedding_base_url`.

**Stored on `chunks`:** `content` (chunk text), `embedding` (pgvector `Vector()`), `position`, `section_path`, `chunk_type`, `page`, `document_id`.

### 5. Required Understanding and publication

**Module:** `lucid.understanding.service`

The worker analyzes retained original source evidence. Classification, entity
analysis and summary must succeed; each selected extractable class must also
have a successful extraction. Successful analysis may select no classes or
extract no objects. Partial coverage, failed stages and missing results are not
successful empty results. A generation and request fence prevents an older
analysis from making changed source evidence ready. The current summary and
report must be published before the document becomes `ready`.

Validated entity mentions and related-document suggestions are derived from
Understanding; their presence or absence alone does not prove a fact. See the
[Understanding guide](../guides/document-understanding.md) for inspection,
retry and model configuration.

## Data flow summary

| Table | Written by stage | Key columns |
|---|---|---|
| `sources` | Acquire (get-or-create) | `name` |
| `documents` | Normalize | `raw_content`, `normalized_content`, `canonical_json`, `status`, `error_message` |
| `chunks` | Embed | `content`, `embedding`, `position`, `section_path`, `chunk_type`, `page` |
| `summaries` | Summarize | `content` |
| `entities` | Extract entities | `name`, `entity_type`, `description` |
| `document_entities` | Extract entities | `document_id`, `entity_id`, `mention_count` |
| `links` | Compute links | `from_document_id`, `to_document_id`, `link_type`, `score`, `evidence` |

## Error handling

Documents enter `pending` or `processing` during intake and stay `processing`
while required Understanding is queued or running. Capture, indexing or queueing
failure marks the document `failed`. Required Understanding that fails, is
partial or is cancelled also marks it `failed`; inspect its report and retry
after correcting the cause. A successful current report and current summary
allow the transition to `ready`. Retrying analysis uses retained evidence without
refetching or re-embedding it. The document retry endpoint chooses the appropriate
recovery path for a failed ingestion or required analysis.

Source changes and newer requests fence stale publication. See the
[Understanding guide](../guides/document-understanding.md) for upgrade and
retained-source limitations.
