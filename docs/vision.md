# Private Knowledge Engine Product Vision

## Table of Contents

- [Overview](#overview)
- [Product Goals](#product-goals)
- [Core User Experience](#core-user-experience)
- [Supported Knowledge Sources](#supported-knowledge-sources)
- [Knowledge Processing Capabilities](#knowledge-processing-capabilities)
- [Cross-Referencing and Graph Features](#cross-referencing-and-graph-features)
- [System Architecture](#system-architecture)
- [Architectural Decisions](#architectural-decisions)
- [Deferred Decisions](#deferred-decisions)
- [Source and Format Challenges](#source-and-format-challenges)
- [Roadmap Shape](#roadmap-shape)
- [Open Questions](#open-questions)

## Overview

This document describes a high-level product vision for a private, single-user, local-first knowledge engine that ingests documents and personal information streams, enriches them with AI, and exposes them through an MCP-compatible backend so any compatible AI client can query the system. The core idea is to build a durable personal knowledge substrate rather than a single-purpose chat UI, with strong support for cross-referencing documents, notes, feeds, email, calendar, and other personal sources.[Sources: 1, 2, 3]

The system is intended to accept heterogeneous inputs such as URLs, PDFs, markdown files, short notes, audio/video transcripts, RSS feeds, email, and calendar data, normalize them into a common representation, and then generate summaries, key takeaways, entities, typed relationships, and retrieval indexes over that corpus.[Sources: 4, 5, 6, 7]

A major architectural principle is to treat the MCP server as the interoperability layer and keep the core backend independent from any one UI or AI product. This keeps the system portable across clients while preserving space for a specialized graph-oriented experience later.[Sources: 1, 8, 3]

## Current platform direction

As of 2026-11-14, Hermione remains a private single-user client-server system:
a Python/FastAPI/MCP backend with Postgres/pgvector and Procrastinate workers,
used by independent React web, Tauri desktop, and CLI clients. Local-first means
the operator controls the server, data, and model endpoints; the client need not
run on the same machine as the backend.

The next priority is repeatable private server deployment and operation,
followed by measured server-side decision models for triage. Native monolith
packaging and the associated language/database rewrite are deferred. The
execution source of truth is [the roadmap](roadmap.md).

## Product Goals

The product should serve as a private personal knowledge base with strong AI-native affordances, not merely a file repository. It should make it easy to ingest new information, preserve provenance, summarize content, surface related material, and answer questions with source-backed context across multiple personal and document-centric modalities.[Sources: 9, 5, 10]

The primary goals are:

- Maintain a unified personal library across documents, notes, feeds, email, and calendar.[Sources: 10, 11]
- Generate summaries and key takeaways for every ingested item.[Sources: 5, 12]
- Extract entities and relationships so the system can connect ideas across sources.[Sources: 13, 14, 15]
- Support high-quality local retrieval with hybrid search, metadata filters, and reranking.[Sources: 16, 17, 18]
- Remain private, local-first, and single-user in scope.[Sources: 19, 1]
- Expose capabilities through MCP so any compatible AI client can use the knowledge base.[Sources: 1, 2, 3]

## Core User Experience

The intended experience is that every piece of incoming information can become an addressable knowledge object. Each object should retain its source, normalized content, summary, key takeaways, source-specific metadata, related entities, and related documents, so that the system answers both direct factual queries and broader synthesis questions.[Sources: 5, 6, 10]

Representative user-facing capabilities include:

| Capability | Description |
|---|---|
| Ingest content | Add URLs, PDFs, markdown files, spreadsheets, notes, RSS items, emails, calendar events, audio, or video transcripts into the knowledge base.[Sources: 4, 5, 6, 7] |
| Summarize items | Produce a concise summary and 5–10 key takeaways for each item.[Sources: 5, 12] |
| Query corpus | Ask questions across all sources with citations back to the source material.[Sources: 9, 20, 21] |
| Find related items | Surface similar or linked documents, emails, meetings, feed items, or notes.[Sources: 22, 13, 15] |
| Traverse entities | Explore people, organizations, projects, topics, and other extracted entities across sources.[Sources: 13, 14, 15] |
| Relationship-aware search | Ask comparative or connective questions such as what supports, contradicts, extends, or references a topic.[Sources: 22, 14, 10] |
| Use from any AI client | Access the system through MCP tools and resources rather than a tightly coupled UI.[Sources: 1, 8, 3] |

## Supported Knowledge Sources

The system should explicitly support multiple source families and treat them as first-class citizens in the same corpus. This matters because the long-term value comes from cross-referencing rather than from handling only PDFs or only notes.[Sources: 10, 11]

### Initial source set

| Source type | Examples | Notes |
|---|---|---|
| Documents | PDF, DOCX, markdown, TXT, HTML, XLSX/CSV exports | Core knowledge ingestion path.[Sources: 5, 6, 23] |
| URLs | Articles, docs, blog posts, web pages | Must normalize fetched content into a stable internal representation.[Sources: 4, 5] |
| Notes | Short notes, pasted text, annotations | Lightweight capture path for ad hoc knowledge.[Sources: 9] |
| Audio/video | Podcasts, meeting recordings, lectures, local media | Requires transcription, timestamps, and ideally speaker awareness.[Sources: 24, 7, 25] |

### Planned future sources

| Source type | Why it matters |
|---|---|
| RSS feeds | Continuous passive ingestion of articles and updates into the corpus. |
| Email | High-value source for commitments, context, and project knowledge.[Sources: 10, 11] |
| Calendar | Adds time, meetings, people, and planned work as structured context.[Sources: 10, 11] |

### Knowledge source convergence

```mermaid
flowchart TD
    A[URLs] --> N[Normalization Layer]
    B[Documents] --> N
    C[Notes] --> N
    D[Audio / Video] --> T[Transcription]
    T --> N
    E[RSS] --> N
    F[Email] --> N
    G[Calendar] --> N
    N --> K[Canonical Knowledge Objects]
    K --> S[Summaries]
    K --> R[Retrieval Indexes]
    K --> X[Entities and Relationships]
```

## Knowledge Processing Capabilities

The most important product capabilities happen after ingestion. The system should not only store content but convert it into a queryable and connected knowledge representation that preserves provenance and enables synthesis.[Sources: 5, 10]

### Enrichment pipeline outputs

For each ingested item, the system should aim to produce:

- Canonical normalized content: for documents, a `DoclingDocument` JSON stored as the durable representation, with markdown as a derived view for model input and human inspection; for notes and URL content, markdown only.
- A concise summary.[Sources: 5, 12]
- Key takeaways.[Sources: 5, 12]
- Topics and tags.[Sources: 5, 10]
- Extracted entities such as people, organizations, projects, places, products, dates, and concepts.[Sources: 13, 14, 15]
- Related items based on semantic similarity and extracted evidence.[Sources: 13]
- Typed relationships such as supports, contradicts, references, same_topic_as, and discussed_in.[Sources: 14, 10, 15]

### Retrieval capabilities

The retrieval layer should combine several techniques rather than relying on pure vector search. Hybrid retrieval and reranking are repeatedly recommended for higher-quality RAG systems because exact keywords, metadata, and semantic meaning all matter in real corpora.[Sources: 16, 17, 18]

| Retrieval layer | Role |
|---|---|
| Vector search | Captures semantic similarity between the query and content chunks.[Sources: 16, 18] |
| Full-text search | Preserves exact matches for identifiers, names, codes, and specific terminology.[Sources: 17, 26] |
| Metadata filtering | Narrows search by source, date, tags, thread, event, or collection.[Sources: 27, 28, 29] |
| Reranking | Improves final relevance among retrieved candidates.[Sources: 16, 18] |
| Relationship-aware expansion | Adds connected entities or documents for synthesis-heavy questions.[Sources: 22, 10, 15] |

### Processing lifecycle

```mermaid
flowchart LR
    A[Source Item] --> B[Acquire]
    B --> C[Normalize]
    C --> D[Chunk]
    D --> E[Embed]
    E --> F[Summarize]
    F --> G[Extract Entities]
    G --> H[Extract Relationships]
    H --> I[Index and Store]
    I --> J[Queryable Knowledge Base]
```

## Cross-Referencing and Graph Features

The graph-oriented aspects of the product should remain a core part of the vision even if the first implementation is deliberately lightweight. The system should connect ideas across documents, meetings, emails, and notes, rather than treating every source as an isolated file.[Sources: 22, 13, 10]

A practical first target is GraphRAG-lite: store entities, extracted relationships, and typed document links in Postgres, then use them to enhance retrieval and synthesis. Full graph traversal and a dedicated graph UX can remain future work.[Sources: 22, 10, 31, 15]

### Relationship model

| Relationship class | Example |
|---|---|
| Similarity | Document A is semantically related to Document B.[Sources: 13] |
| Reference | An email references a proposal document.[Sources: 10] |
| Discussion | A calendar event discussed a topic found in a note or recording.[Sources: 10, 11] |
| Support / contradiction | One source reinforces or disagrees with another.[Sources: 10] |
| Shared entity | Multiple sources mention the same person, project, or concept.[Sources: 13] |

### Knowledge graph concept

```mermaid
graph TD
    D1[Document]
    E1[Email]
    C1[Calendar Event]
    N1[Note]
    P1[Project Entity]
    H1[Person Entity]
    T1[Topic Entity]

    D1 -->|mentions| P1
    E1 -->|mentions| H1
    C1 -->|about| P1
    N1 -->|about| T1
    D1 -->|supports| N1
    E1 -->|references| D1
    C1 -->|discussed| D1
    H1 -->|works_on| P1
    P1 -->|related_to| T1
```

## System Architecture

The architecture should be backend-first and MCP-native at the boundary. The MCP server should expose tools and resources, while the core logic lives in internal services and workers that ingest, enrich, index, and retrieve knowledge.[Sources: 1, 8, 2, 32]

### High-level architecture

```mermaid
flowchart TD
    U[AI Client] --> M[MCP Server]
    M --> Q[Query Service]
    M --> I[Ingest Service]
    M --> G[Graph / Relationship Service]

    I --> W[Background Workers]
    W --> P[Parsing and Normalization]
    W --> E[Enrichment]
    W --> IDX[Indexing]

    Q --> DB[(Postgres + pgvector)]
    G --> DB
    IDX --> DB
    P --> FS[(Local File Store / Blob Storage)]
    E --> DB
```

### Core components

| Component | Role |
|---|---|
| MCP server | Interoperability layer for tools and resources consumed by AI clients.[Sources: 1, 8, 3] |
| Ingest service | Accepts new content from files, URLs, notes, feeds, email, and calendar.[Sources: 4, 5][Sources: 10] |
| Background workers | Run asynchronous parsing, transcription, enrichment, and indexing jobs.[Sources: 10] |
| Query service | Handles hybrid retrieval, reranking, and source-backed answers.[Sources: 16, 17, 18] |
| Relationship service | Stores and serves entities, triples, and document links.[Sources: 22, 10, 15] |
| Postgres + pgvector | Unified relational, metadata, and vector store for the local app.[Sources: 34, 35, 36, 37] |
| Local file store | Stores raw files, artifacts, media, and original source payloads. |

## Architectural Decisions

These decisions have effectively been made during the product exploration and should be treated as current defaults.

### Confirmed decisions

| Area | Decision | Rationale |
|---|---|---|
| Product shape | Private, single-user client-server system | Operator-controlled backend and data with independent clients; multiuser governance remains outside scope. |
| Language | Python | Best ecosystem for document parsing, OCR, transcription, and AI-heavy pipelines.[Sources: 5, 6, 7, 38] |
| Integration surface | MCP server | Keeps the backend usable from any compatible AI client.[Sources: 1, 8, 3] |
| Primary database | Postgres + pgvector | Unifies relational, JSON-like metadata, blobs, and vectors in one system with strong ecosystem support.[Sources: 34, 35, 36, 37] |
| Retrieval strategy | Hybrid retrieval | Combines semantic, lexical, and metadata signals for better quality.[Sources: 16, 17, 18] |
| Ranking strategy | Reranking after retrieval | Commonly one of the strongest relevance improvements.[Sources: 16, 18] |
| Graph strategy | GraphRAG-lite in Postgres | Captures entities and typed links without requiring a separate graph DB.[Sources: 22, 10, 31, 15] |
| Processing model | Async jobs and workers | Better fit for slow parsing, OCR, transcription, and re-indexing workloads.[Sources: 10] |
| Source model | Multi-source unified corpus | Necessary for future cross-referencing across documents, RSS, email, and calendar.[Sources: 10, 11] |

### Canonical architecture principles

- Keep the backend independent from any one UI or desktop client.[Sources: 1, 3]
- Normalize all source types into common canonical knowledge objects before indexing.
- Preserve provenance and source-specific metadata for every item.[Sources: 10, 11]
- Store both semantic representations and explicit relationships.[Sources: 13, 14, 15]
- Favor a lightweight graph enhancement over a separate graph platform initially.[Sources: 10]

## Deferred Decisions

Several important questions should remain visible so they are not forgotten, but they do not need to block an initial high-level product direction.

### Deferred for later phases

| Area | Deferred choice | Why deferred |
|---|---|---|
| Native UI | Whether to replace the React web/Tauri client with a native UI | Existing clients are implemented; native monolith work is deferred in favor of server deployment. |
| Graph UX | Specialized graph exploration and relationship visualization | Likely requires a custom interaction model distinct from standard chat UX. |
| Graph database | Whether to add Neo4j, Memgraph, or another graph store | GraphRAG-lite in Postgres is sufficient initially.[Sources: 10] |
| Dedicated vector store | Whether to split vector retrieval into Qdrant or another system later | Postgres + pgvector is sufficient for v1. [Sources: 40, 41, 42] |
| Multimodal image retrieval | Whether to support image embeddings and visual search as first-class retrieval paths | Useful later, but not central to v1. [Sources: 29] |
| Deep relationship extraction | How far to go beyond typed links into more exhaustive graph construction | Better informed by real corpus behavior. [Sources: 10] |
| Sync strategy | Polling vs push vs incremental sync by source type | Becomes more important once RSS, email, and calendar are live.  |
| Local model stack | Exact model choices for embeddings, reranking, summarization, and transcription | Product vision should remain model-agnostic. |
| Additional packaging | Whether to offer an embedded native monolith or managed hosting | Current deployment remains a private server with independent clients; alternative packaging is deferred. |

### Decision timing map

```mermaid
gantt
    title Decision Timing Overview
    dateFormat  YYYY-MM-DD
    section Decide Now
    Product scope                   :done, a1, 2026-06-01, 30d
    Python backend                  :done, a2, 2026-06-01, 30d
    Postgres + pgvector             :done, a3, 2026-06-01, 30d
    MCP integration surface         :done, a4, 2026-06-01, 30d
    Hybrid retrieval                :done, a5, 2026-06-01, 30d
    section Decide Later
    Dedicated graph UX              :b1, 2026-08-01, 45d
    Additional source sync modes    :b2, 2026-08-15, 45d
    Optional graph DB               :b3, 2026-09-01, 45d
    Dedicated vector DB             :b4, 2026-10-01, 45d
```

## Source and Format Challenges

A major product risk area is source fidelity. The hardest problems are less about storage and more about parsing, normalization, and preserving structure across heterogeneous inputs.[Sources: 5, 6, 7, 23]

### Highest-risk processing areas

| Area | Why it is challenging |
|---|---|
| PDFs | Reading order, OCR, tables, figures, footnotes, multi-column layouts, and scanned documents are difficult to normalize correctly.[Sources: 5, 12] |
| DOCX | Rich structure such as headings, comments, lists, revisions, and embedded tables can be lost in naive extraction.[Sources: 6, 43] |
| XLSX / tabular docs | Workbooks contain sheets, formulas, headers, tables, and non-prose semantics that should not be flattened too early.[Sources: 6, 23] |
| Audio / video | Long-form ASR requires transcription, timestamping, chunk stitching, and often separate diarization for speakers.[Sources: 24, 7, 25] |
| Cross-source normalization | Documents, feed items, meetings, and emails need a shared canonical model without losing source-specific meaning.[Sources: 5, 6, 11] |
| Typed relationship extraction | Accurate support, contradiction, and reference links are harder than simple semantic relatedness.[Sources: 13][Sources: 10] |

### Processing challenge landscape

```mermaid
mindmap
  root((Processing Challenges))
    Documents
      PDF reading order
      OCR and scans
      Table extraction
      Footnotes and captions
    Office files
      DOCX structure
      XLSX semantics
    Media
      Transcription
      Timestamps
      Speaker diarization
    Knowledge modeling
      Canonical normalization
      Entity extraction
      Typed relations
      Provenance preservation
```

## Roadmap Shape

The roadmap should sequence value in a way that builds a usable knowledge engine early while leaving room for richer graph behavior later.[Sources: 10]

### Suggested phases

| Phase | Focus | Expected outcome |
|---|---|---|
| Phase 1 | Core document and note ingestion, summary generation, hybrid retrieval | Usable local knowledge base for documents, URLs, and notes. |
| Phase 2 | Entity extraction, typed document links, relationship-aware retrieval | Better cross-document synthesis and graph-aware responses.[Sources: 15, 44] |
| Phase 3 | RSS, email, and calendar ingestion | Knowledge graph expands across personal activity streams.[Sources: 10, 11] |
| Phase 4 | Dedicated graph UX and richer source-aware workflows | Purpose-built exploration and discovery layer over the corpus. |

### Phase relationship

```mermaid
flowchart LR
    P1[Phase 1: Core Corpus] --> P2[Phase 2: GraphRAG-lite]
    P2 --> P3[Phase 3: Personal Streams]
    P3 --> P4[Phase 4: Specialized Graph UX]
```

## Open Questions

These questions remain strategically important and should be revisited as the product evolves:

- What should the canonical knowledge object look like across documents, emails, events, and transcripts?[Sources: 5, 6, 11] (Partially answered for documents: `DoclingDocument` JSON is the canonical form, with markdown as a derived view. The form for email, calendar, and transcripts remains open.)
- Which relationship types are most valuable early: reference, discussion, support, contradiction, or shared-entity links?[Sources: 14, 10, 15]
- How much enrichment should happen eagerly at ingest time versus lazily on demand?[Sources: 10]
- Which source-specific metadata should be mandatory for retrieval quality once RSS, email, and calendar are added?[Sources: 27, 28, 29]
- When, if ever, would a separate graph store or vector store be justified over the Postgres-centered design?[Sources: 10]
- What is the right boundary between MCP resources, MCP tools, and any future specialized local UI?

The current direction is coherent without answering all of these immediately. The essential product shape is already clear: a local, private, MCP-exposed knowledge engine built on Python and Postgres + pgvector, with hybrid retrieval and lightweight graph enrichment as the core of the experience.[Sources: 10]


## Bibliography

1. Anthropic — Introducing the Model Context Protocol: https://www.anthropic.com/news/model-context-protocol
2. Google Cloud — What is Model Context Protocol (MCP)? A guide: https://cloud.google.com/discover/what-is-model-context-protocol
3. Stytch — Model Context Protocol (MCP): https://stytch.com/blog/model-context-protocol-introduction/
4. GitHub — awesome-llm-knowledge-bases: https://github.com/SingggggYee/awesome-llm-knowledge-bases
5. Docling: https://www.docling.ai
6. Docling Supported Formats: https://docling-project.github.io/docling/usage/supported_formats/
7. Brown CCV — Comparing Speech-to-text Models: https://docs.ccv.brown.edu/ai-tools/services/transcribe/comparing-speech-to-text-models
8. Webfuse — MCP Cheat Sheet (2026): https://www.webfuse.com/mcp-cheat-sheet
9. Knowbase.ai: https://knowbase.ai
10. Atlan — What Is GraphRAG?: https://atlan.com/know/what-is-graphrag/
11. Arxiv — Metadata-Driven Retrieval-Augmented Generation for Enterprise AI: https://arxiv.org/html/2510.24402v1
12. Docling paper: https://arxiv.org/html/2501.17887v1
13. IBM — What is GraphRAG?: https://www.ibm.com/think/topics/graphrag
14. Memgraph — How Microsoft GraphRAG Works with Graph Databases: https://memgraph.com/blog/how-microsoft-graphrag-works-with-graph-databases
15. GraphRAG — Lexical Graph with Extracted Entities: https://graphrag.com/reference/knowledge-graph/lexical-graph-extracted-entities/
16. Towards Data Science — Hybrid Search and Re-Ranking in Production RAG: https://towardsdatascience.com/hybrid-search-and-re-ranking-in-production-rag/
17. AI A Mastery — Hybrid Search & Filtering: https://aiamastery.substack.com/p/lesson-23-hybrid-search-and-filtering
18. Ubuntu — Hybrid search and reranking: a deeper look at RAG: https://ubuntu.com/blog/hybrid-search-and-reranking-a-deeper-look-at-rag
19. AnythingLLM: https://anythingllm.com
20. Open WebUI RAG docs: https://docs.openwebui.com/features/chat-conversations/rag/
21. Open WebUI Features: https://docs.openwebui.com/features/
22. PuppyGraph — GraphRAG Architecture: https://www.puppygraph.com/blog/graphrag-architecture
23. LlamaIndex — Table Extraction From Documents: https://www.llamaindex.ai/glossary/table-extraction-from-documents
24. YouTube — Multi Speaker Transcription with Speaker IDs with Local Whisper: https://www.youtube.com/watch?v=SAIsk0i7KgU
25. OpenAI — Introducing Whisper: https://openai.com/index/whisper/
26. Superlinked — Optimizing RAG with Hybrid Search & Reranking: https://superlinked.com/blog/optimizing-rag-with-hybrid-search-reranking
27. CodeSignal — Metadata-Based Filtering in RAG Systems: https://codesignal.com/learn/courses/scaling-up-rag-with-vector-databases/lessons/metadata-based-filtering-in-rag-systems
28. AWS — Streamline RAG applications with intelligent metadata filtering: https://aws.amazon.com/blogs/machine-learning/streamline-rag-applications-with-intelligent-metadata-filtering-using-amazon-bedrock-knowledge-bases/
29. MindStudio — How to Build a Multimodal RAG Pipeline with Metadata Filtering: https://www.mindstudio.ai/blog/multimodal-rag-pipeline-metadata-filtering/
30. Towards AI — Custom Reranking in RAG: https://pub.towardsai.net/custom-reranking-in-rag-how-to-combine-semantic-and-keyword-scores-for-better-relevance-3cea3a9d8fe7
31. LinkedIn — Do We Really Need GraphRAG?: https://www.linkedin.com/pulse/do-we-really-need-graphrag-practical-hands-on-guide-pavan-belagatti-mbl2c
32. Zuplo — What Is an MCP Server?: https://zuplo.com/learning-center/what-is-an-mcp-server
33. DEV — Production-Grade GraphRAG Data Pipeline: https://dev.to/jamesli/-production-grade-graphrag-data-pipeline-end-to-end-construction-from-pdf-parsing-to-knowledge-1dhj
34. PingCAP — Vector Search Overview: https://docs.pingcap.com/ai/vector-search-overview
35. PostgreSQL extensions article: https://dev.to/finny_collins/7-postgresql-extensions-that-will-supercharge-your-database-in-2026-1ab6
36. pgmnemo: https://pgxn.org/dist/pgmnemo/0.8.1/
37. Yugabyte — Multimodal Search with PostgreSQL pgvector: https://www.yugabyte.com/blog/postgresql-pgvector-multimodal-search/
38. GitHub — docling-project/docling: https://github.com/docling-project/docling
39. DEV — What's Changing in Vector Databases in 2026: https://dev.to/actiandev/whats-changing-in-vector-databases-in-2026-3pbo
40. ZenML — Best Vector Databases for RAG: https://www.zenml.io/blog/vector-databases-for-rag
41. PingCAP — Best Vector Database for RAG (2026 Guide): https://www.pingcap.com/ko/compare/best-vector-database/
42. DigitalApplied — Vector Databases for AI Agents 2026: https://www.digitalapplied.com/blog/vector-databases-for-ai-agents-pinecone-qdrant-2026
43. OpenArchiver OCR Service / Apache Tika reference: https://docs.openarchiver.com/services/ocr-service.html
44. Obsidian Forum — Local Graph RAG made easy (LightRAG integration): https://forum.obsidian.md/t/neural-composer-local-graph-rag-made-easy-lightrag-integration/109891
