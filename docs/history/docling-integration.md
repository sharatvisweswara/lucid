# Docling integration plan

## Status

Implemented in `33217d8`. Docling is the canonical document parser; canonical
JSON, derived markdown, and structure-aware chunk metadata are stored by the
current ingestion pipeline. This plan is retained as the implementation record.

Replace markitdown with Docling as the document parsing layer. Store the structured `DoclingDocument` JSON as the canonical representation; markdown becomes a derived view. Switch from fixed-size chunking to structure-aware chunking using Docling's `HybridChunker`.

## Docling API reference (for implementor)

### Conversion

```python
from docling.document_converter import DocumentConverter

converter = DocumentConverter()
result = converter.convert(source="path/to/file.pdf")  # or a URL string
doc = result.document  # DoclingDocument
```

`DocumentConverter` accepts local file paths or URLs directly. For bytes-in-memory, write to a temp file first (same pattern as current markitdown usage).

Supported formats out of the box: PDF, DOCX, XLSX, PPTX, HTML, Markdown, CSV, images (PNG/JPEG/TIFF/BMP/WEBP), LaTeX, AsciiDoc, WebVTT, and several XML variants.

### Serialization

```python
doc.export_to_dict()       # -> dict (lossless JSON-serializable)
doc.export_to_markdown()   # -> str
doc.save_as_json("out.json")
```

### Chunking

```python
from docling.chunking import HybridChunker

chunker = HybridChunker()  # uses a default tokenizer
chunks = list(chunker.chunk(dl_doc=doc))

for chunk in chunks:
    chunk.text          # plain text of the chunk
    chunk.meta.headings # list[str] | None — heading hierarchy
    chunk.meta.doc_items  # list[DocItem] — source document items
    chunk.meta.origin   # DocumentOrigin | None

    # Get text with heading context prepended (for embeddings):
    enriched = chunker.contextualize(chunk)
```

Chunk model is `DocChunk(BaseChunk)` with `meta: DocMeta`. `DocMeta` has fields: `doc_items`, `headings`, `captions` (deprecated), `origin`. Each `DocItem` carries page number, bounding box, and item type (paragraph, table, heading, list, etc.).

## Changes

### 1. Dependencies (`pyproject.toml`)

- Add `docling>=2.90`
- Remove `markitdown[pdf]`
- Keep `trafilatura` (still used for URL content extraction — Docling can parse HTML but trafilatura is better at extracting article content from noisy web pages)

### 2. Database migration (new Alembic migration)

Add to `documents` table:
- `canonical_json JSONB` — nullable, stores `DoclingDocument.export_to_dict()` output

Add to `chunks` table:
- `section_path text` — nullable, semicolon-joined heading hierarchy from `chunk.meta.headings`
- `chunk_type varchar(50)` — nullable, e.g. "paragraph", "table", "list"
- `page integer` — nullable, page number when available
- `meta JSONB` — nullable, catch-all for any other structural data from `DocItem`

All new columns are nullable so existing rows are unaffected.

### 3. Models (`src/hermione/models/knowledge.py`)

Add corresponding mapped columns to `Document` and `Chunk` classes matching the migration above.

### 4. Normalize rewrite (`src/hermione/ingest/normalize.py`)

Replace the module. New interface:

```python
@dataclass
class NormalizedDocument:
    markdown: str                # derived markdown view
    canonical_json: dict | None  # DoclingDocument dict (None for notes)

def normalize(raw: bytes, content_type: str, note_text: str | None = None) -> NormalizedDocument:
```

Implementation:
- Notes (`text/x-note`): return `NormalizedDocument(markdown=note_text, canonical_json=None)`
- HTML from URLs (`text/html`): keep using `trafilatura.extract()` for content extraction, then pass the extracted text through Docling for structure. Or just use trafilatura result directly — markdown only, no canonical JSON. (URLs produce noisy HTML that Docling won't necessarily improve over trafilatura.)
- Plain text / markdown (`text/plain`, `text/markdown`): decode bytes, pass through Docling's markdown backend to get a DoclingDocument, export both JSON and markdown.
- Documents (PDF, DOCX, XLSX, etc.): write bytes to temp file, `DocumentConverter().convert(tmp_path)`, export JSON and markdown.

Keep the `_clean_text()` helper and apply it to the markdown output.

### 5. Chunking rewrite (`src/hermione/ingest/chunk.py`)

Replace with two functions:

```python
@dataclass
class ChunkWithMeta:
    text: str
    section_path: str | None
    chunk_type: str | None
    page: int | None
    meta: dict | None

def chunk_document(doc_dict: dict) -> list[ChunkWithMeta]:
    """Structure-aware chunking via Docling's HybridChunker."""
    # Reconstruct DoclingDocument from dict, run HybridChunker, map results

def chunk_text(text: str, size: int = 1500, overlap: int = 200) -> list[ChunkWithMeta]:
    """Fallback: fixed-size chunking for notes/plain text without a DoclingDocument."""
    # Keep existing logic, wrap results in ChunkWithMeta with None metadata fields
```

For `chunk_document`:
1. Load `DoclingDocument` from the stored dict (it's a Pydantic model, so `DoclingDocument.model_validate(doc_dict)` or equivalent)
2. Create `HybridChunker()` with default tokenizer
3. Iterate chunks, extract: `chunk.text`, `chunk.meta.headings` (join with " > " for `section_path`), page number from first `doc_item.prov` if available, item type from first `doc_item`
4. Return list of `ChunkWithMeta`

### 6. Ingest service (`src/hermione/ingest/service.py`)

Update `ingest_and_process()`:

1. Call `normalize()` — now returns `NormalizedDocument` instead of `str`
2. Store `normalized.canonical_json` on `doc.canonical_json`
3. Store `normalized.markdown` on `doc.normalized_content`
4. Choose chunking path:
   - If `canonical_json` is not None → `chunk_document(canonical_json)`
   - Else → `chunk_text(markdown)`
5. When creating `Chunk` rows, populate the new metadata columns from `ChunkWithMeta`
6. Rest of pipeline (embed, summarize, entities) operates on `normalized.markdown` as before — no changes needed downstream

### 7. Query service (minor, `src/hermione/query/service.py`)

Add the new chunk metadata fields to `ChunkResult`:
- `section_path: str | None = None`
- `chunk_type: str | None = None`
- `page: int | None = None`

Populate them when building results in `search_chunks()` and `_ranked_chunks()`. This gives RAG answers better source attribution.

### 8. Tests

- `test_normalize.py`: update for new `NormalizedDocument` return type. Test PDF/DOCX paths produce non-None `canonical_json`. Test HTML path still works. Test note path returns `canonical_json=None`.
- `test_chunk.py`: test `chunk_document()` with a simple DoclingDocument dict. Test `chunk_text()` fallback still works. Test that metadata fields are populated.
- `test_pipeline.py`: update to expect new columns on created documents and chunks.

### 9. Documentation

**`CLAUDE.md`** — three updates:
1. Line 21, Architectural Decisions: change `markitdown (PDF, DOCX, XLSX) + trafilatura (web content extraction)` → `Docling (PDF, DOCX, XLSX, HTML, images) + trafilatura (web content extraction for URLs)`
2. Lines 46-48, Database Schema: mention `canonical_json` on documents and structural metadata columns on chunks
3. Line 44, Processing Pipeline: update to `Source item → Acquire → Convert (Docling) → Store canonical JSON → Derive markdown → Chunk (structure-aware) → Embed → Summarize → Extract entities → Extract relationships → Index/Store → Queryable`

**`docs/vision.md`** — two updates:
1. Line 102, enrichment pipeline outputs: change "Canonical normalized content, typically markdown or structured text" → note that documents use DoclingDocument JSON as canonical form, with markdown as a derived view
2. Line 341, open questions: annotate that the canonical knowledge object question is now partially answered for documents (DoclingDocument JSON), while the form for email/calendar/transcripts remains open
