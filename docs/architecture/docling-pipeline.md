# Docling-based document processing pipeline

This pipeline uses **Docling** as the canonical ingestion layer so a system can accept many document types and normalize them into one structured internal representation before downstream indexing, retrieval, and summarization.[cite:121][cite:129]

## Goals

The pipeline is designed for a document indexing system with a "librarian" experience on top: users can drop in arbitrary files, the system preserves document structure, and downstream features operate on natural chunks rather than on a flattened summary.[cite:124][cite:129]

Markdown is treated as a derived view, not the system of record. It is useful for human-facing summaries and LLM-facing text, while the canonical internal representation remains the richer structured document object.[cite:121][cite:122][cite:128]

## Canonical representation

Docling supports a wide range of source formats, including PDF, DOCX, XLSX, PPTX, HTML, Markdown, images, audio, WebVTT, and several XML variants, and converts them into a unified `DoclingDocument` model.[cite:121][cite:124]

That `DoclingDocument` is the core object stored or serialized in the pipeline. Docling describes it as a unified document representation, and it can be exported as lossless JSON as well as Markdown, HTML, or plain text.[cite:122][cite:129]

## Pipeline stages

### 1. Ingest

Accept an uploaded file and pass it through Docling. The output is a normalized `DoclingDocument` that preserves hierarchy, layout-aware structure, tables, reading order, and other document semantics when available.[cite:86][cite:129]

### 2. Persist normalized document

Store the canonical document as structured JSON derived from `DoclingDocument`. This JSON becomes the durable representation used for reprocessing, auditing, and traceability.[cite:121][cite:128]

### 3. Derive natural chunks

Generate chunk candidates from the canonical document using natural structural boundaries such as sections, subsections, paragraphs, tables, and other typed blocks. For retrieval systems, structure-aware chunking generally performs better than naive fixed-size splitting because it preserves semantic coherence.[cite:76][cite:73]

Each chunk should carry metadata such as document ID, section path, source node ID, page or location metadata when available, and parent-child relationships. Keeping structural metadata attached to chunks improves downstream retrieval and source attribution.[cite:140][cite:141]

### 4. Build LLM-facing views

From the same canonical document, produce derived text views for downstream models. Markdown is a good choice for these views because Docling exports it directly and because Markdown is convenient for model input and human inspection.[cite:121][cite:122]

These views are not authoritative; they are generated from the canonical document only for tasks like summarization, extraction, and debugging.[cite:128][cite:129]

### 5. Create presentation summary

Generate one short Markdown summary for presentation. This is a human-facing artifact that gives readers a concise overview of the document without replacing the full chunked representation used elsewhere in the system.[cite:121][cite:142]

### 6. Index chunks for RAG and librarian workflows

Index the natural chunks, not the single summary, into the retrieval system. Retrieval, grounding, highlighting, and librarian-style question answering should operate over the chunk set so answers can point back to real source regions of the document.[cite:71][cite:140][cite:141]

### 7. Run extraction and enrichment

Run NER, classification, topic extraction, or LLM enrichment on the natural chunks or other derived views, while preserving references back to the originating nodes in the canonical document. This allows extracted entities and topics to be attached to real source structure instead of to free-floating text.[cite:103][cite:119][cite:129]

## Why this design works

This design separates three concerns cleanly: canonical storage, model-friendly text generation, and retrieval indexing. The system of record is the structured document, the summary is a compact presentation layer, and the retrieval substrate is the set of natural chunks.[cite:122][cite:128][cite:141]

That separation makes iteration easier. Summarization can change later without rethinking the index format, and chunking or enrichment can evolve without losing the original normalized document representation.[cite:121][cite:129]

## Recommended outputs per document

For each ingested document, the system should produce:

- Canonical structured document JSON from `DoclingDocument`.[cite:121][cite:129]
- A chunk collection with content plus structural metadata for retrieval.[cite:71][cite:140]
- A short Markdown summary for presentation.[cite:121][cite:142]
- Optional enrichment artifacts such as entities, topics, and categories linked back to source chunks.[cite:103][cite:119]

## Practical default

If one library is desired for broad document support and a unified internal representation, Docling is the strongest default for this architecture. It is especially suitable when Markdown is only a derived format and the real objective is a durable, structure-aware indexing pipeline for many document types.[cite:121][cite:122][cite:124]
