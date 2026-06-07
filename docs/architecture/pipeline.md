# Processing pipeline

## Overview

Every piece of content — URL, file, or note — passes through the same linear pipeline before it's queryable. The pipeline is synchronous within a single database transaction; if any stage before embedding fails, the document is marked `failed` and no partial data is committed. Entity extraction runs after the transaction commits and is non-fatal.

```mermaid
flowchart TD
    A([Source item]) --> B[Acquire]
    B --> C{Content type?}
    C -->|note| D[Pass text through directly]
    C -->|HTML / URL| E[trafilatura extraction]
    C -->|PDF / DOCX / XLSX\ntext / markdown| F[Docling convert]
    D --> G[NormalizedDocument\nmarkdown only]
    E --> G
    F --> H[NormalizedDocument\nmarkdown + canonical JSON]
    G --> I{canonical_json?}
    H --> I
    I -->|yes| J[chunk_document\nDocling HybridChunker]
    I -->|no| K[chunk_text\nfixed-size fallback]
    J --> L[ChunkWithMeta list\ntext + section_path + chunk_type + page]
    K --> L
    L --> M[embed_texts\nOllama embedding model]
    M --> N[Write chunks to DB\nchunks table]
    N --> O[summarize\nLLM call]
    O --> P[Write summary to DB\nsummaries table]
    P --> Q[Set status = ready\ncommit]
    Q --> R[extract_entities\nLLM call]
    R --> S[upsert_entities\nentities + document_entities tables]
    S --> T[compute_document_links\nlinks table]
    T --> U([Queryable])
```

## Stages

### 1. Acquire

**Module:** `hermione.ingest.acquire`

Fetches raw bytes and attaches content type and provenance metadata.

| Input type | Function | Output |
|---|---|---|
| URL | `acquire_url(url)` | HTTP response bytes, content-type from header |
| Local file | `acquire_file(path)` | File bytes, content-type from extension map |
| Note | `acquire_note(text)` | Empty bytes, `content_type="text/x-note"` |

All three return an `AcquiredContent(raw_bytes, content_type, title, meta)` dataclass.

### 2. Normalize

**Module:** `hermione.ingest.normalize`  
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

**Module:** `hermione.ingest.chunk`

Splits the normalized content into overlapping segments for embedding. The path depends on whether a `canonical_json` is available.

**Structure-aware path — `chunk_document(doc_dict)`:**  
Reconstructs a `DoclingDocument` from the stored dict and runs Docling's `HybridChunker`. Each chunk carries heading hierarchy (`section_path`), item type (`chunk_type`: paragraph, table, list, etc.), and page number when available.

**Fallback path — `chunk_text(text, size=1500, overlap=200)`:**  
Used for notes and any content that produced no canonical JSON. Splits by paragraphs, then sentences, then words. No structural metadata.

Both paths return `list[ChunkWithMeta]` with fields: `text`, `section_path`, `chunk_type`, `page`, `meta`.

### 4. Embed

**Module:** `hermione.embed`

Calls an OpenAI-compatible embeddings endpoint (default: Ollama) for each chunk text, one at a time. Batching is avoided because Ollama rejects multi-item inputs that individually fit the context window.

```
embed_texts(texts) -> list[list[float]]
```

The embedding model and base URL are set via `settings.embedding_model` and `settings.embedding_base_url`.

**Stored on `chunks`:** `content` (chunk text), `embedding` (pgvector `Vector()`), `position`, `section_path`, `chunk_type`, `page`, `document_id`.

### 5. Summarize

**Module:** `hermione.llm`

Generates a short summary paragraph plus up to five key takeaways in markdown. Operates on `normalized_content` (truncated to 12 000 characters).

Short notes (content type `text/x-note`, length ≤ `chunk_size`) skip the LLM call and use the note text itself as the summary.

**Stored on `summaries`:** `content` (markdown), `document_id`.

### 6. Extract entities

**Module:** `hermione.llm`, `hermione.graph.service`

Asks the LLM to identify up to 20 significant named entities in the document. Entity types: `person`, `organization`, `project`, `product`, `topic`, `concept`, `location`, `event`.

The LLM returns JSON; `_parse_entity_json()` strips markdown fences and validates each entry defensively — malformed output yields an empty list rather than an error.

`upsert_entities()` deduplicates by `(name, entity_type)` case-insensitively. Each entity-document pairing is recorded in `document_entities` with a `mention_count`.

**Stored on `entities`:** `name`, `entity_type`, `description`.  
**Stored on `document_entities`:** `document_id`, `entity_id`, `mention_count`.

### 7. Compute document links

**Module:** `hermione.graph.service`

After entities are stored, `compute_document_links()` finds other documents that share at least two entities with the newly processed document, and creates a `same-topic` link for each. The link score is the fraction of this document's entities that are shared. Existing links are not duplicated.

**Stored on `links`:** `from_document_id`, `to_document_id`, `link_type` (`"same-topic"`), `score`, `evidence` (e.g. "Shares 3 of 7 entities").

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

Document status transitions:

```
pending → processing  (set immediately on document creation)
          processing → ready    (all core stages succeeded)
          processing → failed   (any stage from normalize through summarize raised)
```

The `documents.error_message` column stores the full traceback when status is `failed`. Stages 1–5 (acquire through summarize) run inside a single database transaction; a failure anywhere in that range rolls back chunks, the summary, and sets `status = failed`. The document row itself is committed so the failure is visible.

Entity extraction and link computation (stages 6–7) run after `status = ready` is committed. Failures there are logged but do not change the document status — the document remains queryable even without entity data.

The LLM client (`hermione.llm`) uses an OpenAI-compatible API with a 120-second timeout. Embedding calls have no explicit retry; a network failure propagates as an exception and fails the document.
