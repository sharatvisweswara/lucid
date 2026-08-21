import type {
  ConnectedEntityGroup,
  Document,
  DocumentLink,
  EntityDetail,
  EntityResult,
  InboxItem,
  QuarantineItem,
  SearchResult,
  Stream,
  TriageLabel,
} from "../../types";

const now = Date.now();
const hoursAgo = (h: number) => new Date(now - h * 3_600_000).toISOString();
const daysAgo = (d: number) => new Date(now - d * 86_400_000).toISOString();

export const STREAM_IDS = {
  techRss: "a1000001-0000-4000-8000-000000000001",
  workEmail: "a1000001-0000-4000-8000-000000000002",
  calendar: "a1000001-0000-4000-8000-000000000003",
  failingRss: "a1000001-0000-4000-8000-000000000004",
  disabledRss: "a1000001-0000-4000-8000-000000000005",
  githubHermione: "a1000001-0000-4000-8000-000000000006",
  jiraEng: "a1000001-0000-4000-8000-000000000007",
} as const;

export const DOC_IDS = {
  emailUrgent: "b2000001-0000-4000-8000-000000000001",
  rssArticle: "b2000001-0000-4000-8000-000000000002",
  calendarEvent: "b2000001-0000-4000-8000-000000000003",
  quarantineSpam: "b2000001-0000-4000-8000-000000000004",
  quarantineMaybe: "b2000001-0000-4000-8000-000000000005",
  manualNote: "b2000001-0000-4000-8000-000000000006",
  manualUrl: "b2000001-0000-4000-8000-000000000007",
  pdfDoc: "b2000001-0000-4000-8000-000000000008",
  processingDoc: "b2000001-0000-4000-8000-000000000009",
  failedDoc: "b2000001-0000-4000-8000-000000000010",
  longReader: "b2000001-0000-4000-8000-000000000011",
  entityRich: "b2000001-0000-4000-8000-000000000012",
  noSummary: "b2000001-0000-4000-8000-000000000013",
  promoEmail: "b2000001-0000-4000-8000-000000000014",
  archivedEmail: "b2000001-0000-4000-8000-000000000015",
  githubPR: "b2000001-0000-4000-8000-000000000016",
  jiraIssue: "b2000001-0000-4000-8000-000000000017",
} as const;

export const streams: Stream[] = [
  {
    id: STREAM_IDS.techRss,
    kind: "rss",
    mode: "inbox",
    url: "https://hnrss.org/frontpage",
    title: "Hacker News",
    enabled: true,
    poll_interval_seconds: 3600,
    last_polled_at: hoursAgo(1),
    last_success_at: hoursAgo(1),
    consecutive_failures: 0,
    last_error: null,
    created_at: daysAgo(30),
    config: null,
  },
  {
    id: STREAM_IDS.workEmail,
    kind: "email",
    mode: "capture",
    url: "imap://mail.example.com/INBOX",
    title: "Work Inbox",
    enabled: true,
    poll_interval_seconds: 900,
    last_polled_at: hoursAgo(0.25),
    last_success_at: hoursAgo(0.25),
    consecutive_failures: 0,
    last_error: null,
    created_at: daysAgo(60),
    config: {
      host: "mail.example.com",
      username: "user@example.com",
      mailboxes: ["INBOX"],
      email_capture: { strategy: "starred", initial_backfill_count: 20 },
    },
    capture_status: {
      strategy: "starred",
      label: "Starred / Flagged",
      skipped_count: 3,
      pending_count: 1,
      oldest_skipped_checked_at: hoursAgo(3),
      most_recent_signal_matched_at: hoursAgo(1),
    },
  },
  {
    id: STREAM_IDS.calendar,
    kind: "calendar",
    mode: "capture",
    url: "webcal://calendar.example.com/work.ics",
    title: "Work Calendar",
    enabled: true,
    poll_interval_seconds: 7200,
    last_polled_at: hoursAgo(2),
    last_success_at: hoursAgo(2),
    consecutive_failures: 0,
    last_error: null,
    created_at: daysAgo(45),
    config: null,
  },
  {
    id: STREAM_IDS.failingRss,
    kind: "rss",
    mode: "inbox",
    url: "https://broken-feed.example.com/rss",
    title: "Broken Feed",
    enabled: true,
    poll_interval_seconds: 3600,
    last_polled_at: hoursAgo(3),
    last_success_at: daysAgo(2),
    consecutive_failures: 3,
    last_error: "HTTP 503: Service Unavailable",
    created_at: daysAgo(10),
    config: null,
  },
  {
    id: STREAM_IDS.disabledRss,
    kind: "rss",
    mode: "inbox",
    url: "https://old-blog.example.com/feed",
    title: "Old Blog (disabled)",
    enabled: false,
    poll_interval_seconds: 86400,
    last_polled_at: daysAgo(14),
    last_success_at: daysAgo(14),
    consecutive_failures: 0,
    last_error: null,
    created_at: daysAgo(90),
    config: null,
  },
  {
    id: STREAM_IDS.githubHermione,
    kind: "github",
    mode: "capture",
    url: "https://github.com/hermione-project/hermione",
    title: "hermione-project/hermione",
    enabled: true,
    poll_interval_seconds: 3600,
    last_polled_at: hoursAgo(0.5),
    last_success_at: hoursAgo(0.5),
    consecutive_failures: 0,
    last_error: null,
    created_at: daysAgo(7),
    config: { repos: ["hermione-project/hermione"] },
  },
  {
    id: STREAM_IDS.jiraEng,
    kind: "jira",
    mode: "capture",
    url: "https://myteam.atlassian.net/ENG",
    title: "ENG (myteam.atlassian.net)",
    enabled: true,
    poll_interval_seconds: 1800,
    last_polled_at: hoursAgo(1),
    last_success_at: hoursAgo(1),
    consecutive_failures: 0,
    last_error: null,
    created_at: daysAgo(14),
    config: { site_url: "https://myteam.atlassian.net", project: "ENG", email: "dev@myteam.com" },
  },
];

function doc(partial: Document): Document {
  return partial;
}

export const documents: Record<string, Document> = {
  [DOC_IDS.emailUrgent]: doc({
    id: DOC_IDS.emailUrgent,
    title: "Re: Q2 planning — need your input by EOD",
    status: "ready",
    content_type: "text/plain",
    normalized_content:
      "Hi,\n\nCan you review the attached roadmap and confirm the timeline for the retrieval workstream?\n\nThanks,\nAlex",
    summary: {
      abstract: null,
      summary:
        "**Summary**\n\nAlex requests review of the Q2 roadmap and confirmation of the retrieval workstream timeline by end of day.",
    },
    source_name: "email",
    source_meta: { from: "alex@company.com", subject: "Re: Q2 planning", mailbox: "INBOX" },
    url: null,
    stream_id: STREAM_IDS.workEmail,
    stream_kind: "email",
    external_id: "<msg-001@company.com>",
    error_message: null,
    created_at: hoursAgo(2),
    updated_at: hoursAgo(2),
  }),
  [DOC_IDS.rssArticle]: doc({
    id: DOC_IDS.rssArticle,
    title: "Hybrid retrieval patterns in production RAG systems",
    status: "ready",
    content_type: "text/html",
    normalized_content:
      "# Hybrid retrieval patterns\n\nCombining dense vector search with sparse full-text retrieval improves recall on technical corpora. Reciprocal rank fusion (RRF) is a simple, effective reranking strategy.\n\n## Key takeaways\n\n- Use RRF when you have heterogeneous scoring scales\n- Metadata filters reduce noise before reranking\n- Chunk structure matters more than chunk size alone",
    summary: {
      abstract: null,
      summary:
        "Article covers hybrid retrieval combining vectors and full-text with RRF reranking for production RAG.",
    },
    source_name: "rss",
    source_meta: { feed_title: "Hacker News", link: "https://example.com/hybrid-rag" },
    url: "https://example.com/hybrid-rag",
    stream_id: STREAM_IDS.techRss,
    stream_kind: "rss",
    external_id: "hn-88421",
    error_message: null,
    created_at: hoursAgo(5),
    updated_at: hoursAgo(4),
  }),
  [DOC_IDS.calendarEvent]: doc({
    id: DOC_IDS.calendarEvent,
    title: "1:1 with Morgan — Architecture review",
    status: "ready",
    content_type: "text/calendar",
    normalized_content:
      "Weekly 1:1 to review architecture decisions for the knowledge engine milestone.",
    summary: {
      abstract: null,
      summary: "Recurring 1:1 with Morgan focused on architecture review for the knowledge engine.",
    },
    source_name: "calendar",
    source_meta: {
      organizer: "morgan@company.com",
      location: "Zoom",
      start: hoursAgo(-24),
      end: hoursAgo(-23.5),
    },
    url: null,
    stream_id: STREAM_IDS.calendar,
    stream_kind: "calendar",
    external_id: "evt-2026-0607-001",
    error_message: null,
    created_at: hoursAgo(8),
    updated_at: hoursAgo(8),
  }),
  [DOC_IDS.quarantineSpam]: doc({
    id: DOC_IDS.quarantineSpam,
    title: "You've won a prize!!! Click here now",
    status: "ready",
    content_type: "text/plain",
    normalized_content: "Congratulations! You've been selected for an exclusive offer...",
    summary: null,
    source_name: "email",
    source_meta: { from: "prizes@spam.example", subject: "You've won!" },
    url: null,
    stream_id: STREAM_IDS.workEmail,
    stream_kind: "email",
    external_id: "<spam-001@spam.example>",
    error_message: null,
    created_at: hoursAgo(1),
    updated_at: hoursAgo(1),
  }),
  [DOC_IDS.quarantineMaybe]: doc({
    id: DOC_IDS.quarantineMaybe,
    title: "Invoice #48291 — payment reminder",
    status: "ready",
    content_type: "text/plain",
    normalized_content: "This is a reminder that invoice #48291 is due in 3 days.",
    summary: { abstract: null, summary:"Payment reminder for invoice #48291, due in 3 days." },
    source_name: "email",
    source_meta: { from: "billing@vendor.io", subject: "Invoice reminder" },
    url: null,
    stream_id: STREAM_IDS.workEmail,
    stream_kind: "email",
    external_id: "<inv-48291@vendor.io>",
    error_message: null,
    created_at: hoursAgo(3),
    updated_at: hoursAgo(3),
  }),
  [DOC_IDS.manualNote]: doc({
    id: DOC_IDS.manualNote,
    title: "Meeting notes — Hermione UI kickoff",
    status: "ready",
    content_type: "text/markdown",
    normalized_content:
      "## Attendees\n\n- Sharat\n- Team\n\n## Decisions\n\n- Mock-first UI phase\n- Three-pane shell\n- Inbox-first mental model",
    summary: { abstract: null, summary:"Kickoff notes: mock-first UI, three-pane shell, inbox-first." },
    source_name: "note",
    source_meta: {},
    url: null,
    stream_id: null,
    stream_kind: null,
    external_id: null,
    error_message: null,
    created_at: daysAgo(1),
    updated_at: daysAgo(1),
  }),
  [DOC_IDS.manualUrl]: doc({
    id: DOC_IDS.manualUrl,
    title: "Docling — Document conversion toolkit",
    status: "ready",
    content_type: "text/html",
    normalized_content:
      "Docling parses PDF, DOCX, XLSX, HTML, and images into a canonical document representation suitable for downstream AI pipelines.",
    summary: { abstract: null, summary:"Docling converts heterogeneous documents into canonical representations for AI pipelines." },
    source_name: "url",
    source_meta: { url: "https://github.com/docling-project/docling" },
    url: "https://github.com/docling-project/docling",
    stream_id: null,
    stream_kind: null,
    external_id: null,
    error_message: null,
    created_at: daysAgo(3),
    updated_at: daysAgo(3),
  }),
  [DOC_IDS.pdfDoc]: doc({
    id: DOC_IDS.pdfDoc,
    title: "GraphRAG-lite design memo",
    status: "ready",
    content_type: "application/pdf",
    normalized_content:
      "# GraphRAG-lite\n\nEntities and typed relationships stored as relational data in Postgres. No separate graph database required.",
    summary: { abstract: null, summary:"Design memo for GraphRAG-lite using Postgres for entities and relationships." },
    source_name: "document",
    source_meta: { filename: "graphrag-lite-memo.pdf", pages: 12 },
    url: null,
    stream_id: null,
    stream_kind: null,
    external_id: null,
    error_message: null,
    created_at: daysAgo(5),
    updated_at: daysAgo(5),
  }),
  [DOC_IDS.processingDoc]: doc({
    id: DOC_IDS.processingDoc,
    title: "Large annual report (processing)",
    status: "processing",
    content_type: "application/pdf",
    normalized_content: null,
    summary: null,
    source_name: "document",
    source_meta: { filename: "annual-report-2025.pdf", stage: "chunking" },
    url: null,
    stream_id: null,
    stream_kind: null,
    external_id: null,
    error_message: null,
    created_at: hoursAgo(0.5),
    updated_at: hoursAgo(0.1),
  }),
  [DOC_IDS.failedDoc]: doc({
    id: DOC_IDS.failedDoc,
    title: "Corrupted upload",
    status: "failed",
    content_type: "application/pdf",
    normalized_content: null,
    summary: null,
    source_name: "document",
    source_meta: { filename: "corrupted.pdf" },
    url: null,
    stream_id: null,
    stream_kind: null,
    external_id: null,
    error_message: "Docling conversion failed: invalid PDF structure at byte offset 4096",
    created_at: daysAgo(2),
    updated_at: daysAgo(2),
  }),
  [DOC_IDS.longReader]: doc({
    id: DOC_IDS.longReader,
    title: "Deep dive: personal knowledge engines",
    status: "ready",
    content_type: "text/markdown",
    normalized_content: `# Personal knowledge engines

A personal knowledge engine ingests heterogeneous content, normalizes it, enriches it with AI, and makes it queryable.

## Ingestion

Sources include URLs, files, notes, email, RSS, and calendar events. Each source type has specific metadata.

## Processing

The pipeline runs asynchronously: acquire → convert → chunk → embed → summarize → extract entities → index.

## Retrieval

Hybrid retrieval combines vector search, full-text search, and metadata filtering with RRF reranking.

## Graph

Entities and typed links enable relationship-aware retrieval without a dedicated graph database.

${"Lorem ipsum dolor sit amet. ".repeat(80)}`,
    summary: {
      abstract: null,
      summary:
        "Overview of personal knowledge engines covering ingestion, processing, retrieval, and graph features.",
    },
    source_name: "url",
    source_meta: { url: "https://example.com/pke-deep-dive" },
    url: "https://example.com/pke-deep-dive",
    stream_id: null,
    stream_kind: null,
    external_id: null,
    error_message: null,
    created_at: daysAgo(7),
    updated_at: daysAgo(7),
  }),
  [DOC_IDS.entityRich]: doc({
    id: DOC_IDS.entityRich,
    title: "Hermione architecture overview",
    status: "ready",
    content_type: "text/markdown",
    normalized_content:
      "Hermione uses Postgres with pgvector, Docling for parsing, and an MCP server for interoperability. Ollama provides local-first AI.",
    summary: { abstract: null, summary:"Hermione stack: Postgres/pgvector, Docling, MCP, Ollama." },
    source_name: "note",
    source_meta: {},
    url: null,
    stream_id: null,
    stream_kind: null,
    external_id: null,
    error_message: null,
    created_at: daysAgo(4),
    updated_at: daysAgo(4),
  }),
  [DOC_IDS.noSummary]: doc({
    id: DOC_IDS.noSummary,
    title: "Quick bookmark — no summary yet",
    status: "ready",
    content_type: "text/html",
    normalized_content: "A short page with minimal content.",
    summary: null,
    source_name: "url",
    source_meta: { url: "https://example.com/minimal" },
    url: "https://example.com/minimal",
    stream_id: null,
    stream_kind: null,
    external_id: null,
    error_message: null,
    created_at: daysAgo(1),
    updated_at: daysAgo(1),
  }),
  [DOC_IDS.promoEmail]: doc({
    id: DOC_IDS.promoEmail,
    title: "50% off this weekend only",
    status: "ready",
    content_type: "text/plain",
    normalized_content: "Shop our biggest sale of the season. Use code SAVE50 at checkout.",
    summary: { abstract: null, summary:"Promotional email offering 50% off with code SAVE50." },
    source_name: "email",
    source_meta: { from: "deals@retailer.com", subject: "Weekend sale" },
    url: null,
    stream_id: STREAM_IDS.workEmail,
    stream_kind: "email",
    external_id: "<promo-001@retailer.com>",
    error_message: null,
    created_at: hoursAgo(6),
    updated_at: hoursAgo(6),
  }),
  [DOC_IDS.archivedEmail]: doc({
    id: DOC_IDS.archivedEmail,
    title: "FYI: deploy completed",
    status: "ready",
    content_type: "text/plain",
    normalized_content: "Production deploy v2.4.1 completed successfully.",
    summary: { abstract: null, summary:"Notification that production deploy v2.4.1 completed." },
    source_name: "email",
    source_meta: { from: "ci@company.com", subject: "Deploy notification" },
    url: null,
    stream_id: STREAM_IDS.workEmail,
    stream_kind: "email",
    external_id: "<deploy-001@company.com>",
    error_message: null,
    created_at: daysAgo(1),
    updated_at: daysAgo(1),
  }),
  [DOC_IDS.githubPR]: doc({
    id: DOC_IDS.githubPR,
    title: "feat(retrieval): implement hybrid search endpoint with RRF reranking",
    status: "ready",
    content_type: "text/markdown",
    normalized_content:
      "# feat(retrieval): implement hybrid search endpoint with RRF reranking\n\nAuthor: octocat\nState: open\nURL: https://github.com/hermione-project/hermione/pull/42\n\nImplements the `/api/search` endpoint combining pgvector ANN search with full-text tsvector, reranked via RRF. Closes ENG-123.\n\n## Changes\n- Add `HybridRetriever` class\n- Wire up RRF scoring in `query/service.py`\n- Add integration tests for combined recall",
    summary: {
      abstract: null,
      summary:
        "PR #42 implements hybrid search combining pgvector and full-text search with RRF reranking. Adds `HybridRetriever`, updates `query/service.py`, and includes integration tests. Closes ENG-123.",
    },
    source_name: "github",
    source_meta: {
      repo: "hermione-project/hermione",
      number: 42,
      author: "octocat",
      state: "open",
      labels: ["enhancement", "retrieval"],
      assignees: ["octocat"],
      milestone: "v1.0",
      created_at: daysAgo(3),
      updated_at: daysAgo(0.5),
      url: "https://github.com/hermione-project/hermione/pull/42",
    },
    url: "https://github.com/hermione-project/hermione/pull/42",
    stream_id: STREAM_IDS.githubHermione,
    stream_kind: "github",
    external_id: "hermione-project/hermione#42",
    error_message: null,
    created_at: daysAgo(3),
    updated_at: daysAgo(0.5),
  }),
  [DOC_IDS.jiraIssue]: doc({
    id: DOC_IDS.jiraIssue,
    title: "ENG-123: Implement hybrid retrieval endpoint",
    status: "ready",
    content_type: "text/markdown",
    normalized_content:
      "# ENG-123: Implement hybrid retrieval endpoint\n\nType: Story\nStatus: In Progress\nURL: https://myteam.atlassian.net/browse/ENG-123\n\n## Description\n\nBuild the `/api/search` endpoint that combines dense vector search with sparse full-text retrieval, reranked using Reciprocal Rank Fusion (RRF).\n\n## Acceptance criteria\n- Returns top-k results combining pgvector and tsvector\n- RRF reranking applied\n- Metadata filters supported\n- Integration tests pass",
    summary: {
      abstract: null,
      summary:
        "Story ENG-123 tracks implementation of the hybrid retrieval endpoint combining vector and full-text search with RRF. Acceptance criteria include metadata filters and integration test coverage.",
    },
    source_name: "jira",
    source_meta: {
      project: "ENG",
      key: "ENG-123",
      issue_type: "Story",
      status: "In Progress",
      priority: "High",
      assignee: "Alice Engineer",
      reporter: "Bob PM",
      labels: ["retrieval", "backend"],
      components: ["Search", "API"],
      created_at: daysAgo(10),
      updated_at: daysAgo(1),
      url: "https://myteam.atlassian.net/browse/ENG-123",
    },
    url: "https://myteam.atlassian.net/browse/ENG-123",
    stream_id: STREAM_IDS.jiraEng,
    stream_kind: "jira",
    external_id: "ENG-123",
    error_message: null,
    created_at: daysAgo(10),
    updated_at: daysAgo(1),
  }),
};

export const inboxMeta: Record<
  string,
  {
    archived_at: InboxItem["archived_at"];
    triage_labels: TriageLabel[];
    classifier_score?: number;
    decided_by_rule?: string;
    disposition?: InboxItem["disposition"];
    snoozed_until?: string | null;
    resurfaced_at?: string | null;
  }
> = {
  // RSS (inbox-mode stream) — active items
  [DOC_IDS.rssArticle]: {
    archived_at: null,
    triage_labels: ["informational"],
    classifier_score: 0.72,
    decided_by_rule: "classifier",
    disposition: "admitted",
  },
  // RSS quarantine items (email streams are capture-mode, so quarantine only for inbox-mode streams)
  [DOC_IDS.quarantineSpam]: {
    archived_at: null,
    triage_labels: ["promotional"],
    classifier_score: 0.12,
    disposition: "pending",
  },
  [DOC_IDS.quarantineMaybe]: {
    archived_at: null,
    triage_labels: [],
    classifier_score: 0.58,
    disposition: "pending",
  },
  // archived RSS article
  [DOC_IDS.archivedEmail]: { archived_at: daysAgo(0.5), triage_labels: [] },
};

export const entities: EntityResult[] = [
  {
    entity_id: 1,
    name: "Hermione",
    entity_type: "product",
    description: "Local-first knowledge engine",
    document_count: 8,
  },
  {
    entity_id: 2,
    name: "Postgres",
    entity_type: "technology",
    description: "Relational database with pgvector extension",
    document_count: 5,
  },
  {
    entity_id: 3,
    name: "Docling",
    entity_type: "technology",
    description: "Document conversion toolkit",
    document_count: 3,
  },
  {
    entity_id: 4,
    name: "RRF",
    entity_type: "concept",
    description: "Reciprocal Rank Fusion reranking",
    document_count: 2,
  },
  {
    entity_id: 5,
    name: "Obscure Library",
    entity_type: "technology",
    description: null,
    document_count: 1,
  },
];

export const documentEntities: Record<string, EntityResult[]> = {
  [DOC_IDS.entityRich]: [entities[0]!, entities[1]!, entities[2]!],
  [DOC_IDS.rssArticle]: [entities[3]!, entities[1]!],
  [DOC_IDS.longReader]: [entities[0]!, entities[3]!],
  [DOC_IDS.manualUrl]: [entities[2]!],
  [DOC_IDS.pdfDoc]: [entities[0]!, entities[1]!],
  [DOC_IDS.noSummary]: [
    { ...entities[1]!, document_count: 3 },
    { ...entities[4]!, document_count: 1 },
  ],
};

export const documentLinks: Record<string, DocumentLink[]> = {
  [DOC_IDS.rssArticle]: [
    {
      link_id: 1,
      other_document_id: DOC_IDS.longReader,
      other_title: documents[DOC_IDS.longReader]!.title,
      link_type: "same-topic",
      direction: "outgoing",
      score: 0.87,
      evidence: "Both discuss hybrid retrieval and RAG patterns",
    },
    {
      link_id: 2,
      other_document_id: DOC_IDS.entityRich,
      other_title: documents[DOC_IDS.entityRich]!.title,
      link_type: "same-topic",
      direction: "outgoing",
      score: 0.72,
      evidence: "Shared discussion of Hermione architecture",
    },
  ],
  [DOC_IDS.entityRich]: [
    {
      link_id: 3,
      other_document_id: DOC_IDS.pdfDoc,
      other_title: documents[DOC_IDS.pdfDoc]!.title,
      link_type: "same-topic",
      direction: "outgoing",
      score: 0.91,
      evidence: "GraphRAG-lite memo expands on architecture overview",
    },
  ],
  [DOC_IDS.manualNote]: [],
  [DOC_IDS.githubPR]: [
    {
      link_id: 10,
      other_document_id: DOC_IDS.jiraIssue,
      other_title: "ENG-123: Implement hybrid retrieval endpoint",
      link_type: "github-jira",
      direction: "outgoing",
      score: 0.97,
      evidence: "PR description references ENG-123 via 'Closes ENG-123'",
    },
  ],
  [DOC_IDS.jiraIssue]: [
    {
      link_id: 11,
      other_document_id: DOC_IDS.githubPR,
      other_title: "feat(retrieval): implement hybrid search endpoint with RRF reranking",
      link_type: "github-jira",
      direction: "incoming",
      score: 0.97,
      evidence: "PR #42 implements this story",
    },
  ],
};

export const entityDetails: Record<number, EntityDetail> = {
  1: {
    entity: entities[0]!,
    documents: [
      {
        document_id: DOC_IDS.entityRich,
        title: documents[DOC_IDS.entityRich]!.title,
        mention_count: 4,
        source_meta: {},
        url: documents[DOC_IDS.entityRich]!.url,
      },
      {
        document_id: DOC_IDS.longReader,
        title: documents[DOC_IDS.longReader]!.title,
        mention_count: 12,
        source_meta: documents[DOC_IDS.longReader]!.source_meta,
        url: documents[DOC_IDS.longReader]!.url,
      },
      {
        document_id: DOC_IDS.pdfDoc,
        title: documents[DOC_IDS.pdfDoc]!.title,
        mention_count: 2,
        source_meta: documents[DOC_IDS.pdfDoc]!.source_meta,
        url: documents[DOC_IDS.pdfDoc]!.url,
      },
    ],
    connected_entities: [
      {
        entity_type: "concept",
        entities: [{ entity_id: 4, name: "RRF", entity_type: "concept", shared_document_count: 2 }],
        total_count: 1,
      },
      {
        entity_type: "technology",
        entities: [
          { entity_id: 2, name: "Postgres", entity_type: "technology", shared_document_count: 3 },
          { entity_id: 3, name: "Docling", entity_type: "technology", shared_document_count: 2 },
        ],
        total_count: 2,
      },
    ] satisfies ConnectedEntityGroup[],
    resolved_from_entity_id: null,
    aliases: [],
    curation_events: [],
  },
  2: {
    entity: entities[1]!,
    documents: [
      {
        document_id: DOC_IDS.noSummary,
        title: documents[DOC_IDS.noSummary]!.title,
        mention_count: 3,
        source_meta: documents[DOC_IDS.noSummary]!.source_meta,
        url: documents[DOC_IDS.noSummary]!.url,
      },
    ],
    connected_entities: [],
    resolved_from_entity_id: null,
    aliases: [],
    curation_events: [],
  },
  5: {
    entity: entities[4]!,
    documents: [
      {
        document_id: DOC_IDS.noSummary,
        title: documents[DOC_IDS.noSummary]!.title,
        mention_count: 1,
        source_meta: documents[DOC_IDS.noSummary]!.source_meta,
        url: documents[DOC_IDS.noSummary]!.url,
      },
    ],
    connected_entities: [],
    resolved_from_entity_id: null,
    aliases: [],
    curation_events: [],
  },
};

export const searchResults: SearchResult[] = [
  {
    document_id: DOC_IDS.rssArticle,
    title: documents[DOC_IDS.rssArticle]!.title,
    score: 0.94,
    best_chunk:
      "Combining **dense vector search** with `sparse full-text retrieval` improves recall",
    summary: documents[DOC_IDS.rssArticle]!.summary!.summary ?? "",
    source_name: "rss",
    content_type: documents[DOC_IDS.rssArticle]!.content_type,
    source_meta: documents[DOC_IDS.rssArticle]!.source_meta,
  },
  {
    document_id: DOC_IDS.longReader,
    title: documents[DOC_IDS.longReader]!.title,
    score: 0.88,
    best_chunk: "Hybrid retrieval combines vector search, full-text search, and metadata filtering",
    summary: documents[DOC_IDS.longReader]!.summary!.summary ?? "",
    source_name: "url",
    content_type: documents[DOC_IDS.longReader]!.content_type,
    source_meta: documents[DOC_IDS.longReader]!.source_meta,
  },
  {
    document_id: DOC_IDS.entityRich,
    title: documents[DOC_IDS.entityRich]!.title,
    score: 0.81,
    best_chunk: "Hermione uses Postgres with pgvector, Docling for parsing",
    summary: documents[DOC_IDS.entityRich]!.summary!.summary ?? "",
    source_name: "note",
    content_type: documents[DOC_IDS.entityRich]!.content_type,
    source_meta: documents[DOC_IDS.entityRich]!.source_meta,
  },
];

export const answerFixtures: Record<string, { answer: string; citations: import("../../types").CitedChunk[] }> = {
  default: {
    answer:
      "Hermione uses **hybrid retrieval** combining vector and full-text search with RRF reranking [1]. The stack is built on Postgres with pgvector [2], with Docling handling document parsing [3].",
    citations: [
      {
        document_id: DOC_IDS.rssArticle,
        title: documents[DOC_IDS.rssArticle]!.title,
        summary: "Combining dense vector search with sparse full-text retrieval improves recall.",
        chunk_id: 401,
        section_path: "Hybrid retrieval patterns",
        page: 1,
        order: 0,
        text: "Combining dense vector search with sparse full-text retrieval improves recall on technical corpora.",
      },
      {
        document_id: DOC_IDS.entityRich,
        title: documents[DOC_IDS.entityRich]!.title,
        summary: "Hermione uses Postgres with pgvector for unified relational and vector storage.",
        chunk_id: 17,
        section_path: null,
        page: null,
        order: 0,
        text: "Hermione uses Postgres with pgvector, Docling for parsing",
      },
      {
        document_id: DOC_IDS.manualUrl,
        title: documents[DOC_IDS.manualUrl]!.title,
        summary: "Docling parses PDF, DOCX, XLSX, HTML, and images into structured content.",
        chunk_id: 5,
        section_path: null,
        page: null,
        order: 0,
        text: "Docling parses PDF, DOCX, XLSX, HTML, and images",
      },
    ],
  },
};

export const chatCitations: import("../../types").CitedChunk[] = [
  {
    document_id: DOC_IDS.rssArticle,
    title: documents[DOC_IDS.rssArticle]!.title,
    summary: "Reciprocal rank fusion (RRF) is a simple, effective reranking strategy.",
    chunk_id: 402,
    section_path: "Key takeaways",
    page: 1,
    order: 1,
    text: "Reciprocal rank fusion (RRF) is a simple, effective reranking strategy.",
  },
  {
    document_id: DOC_IDS.entityRich,
    title: documents[DOC_IDS.entityRich]!.title,
    summary: "Hermione uses Postgres with pgvector, Docling for parsing.",
    chunk_id: 18,
    section_path: null,
    page: null,
    order: 0,
    text: "Hermione uses Postgres with pgvector, Docling for parsing",
  },
];

// Seeded full ask/search sessions. The mock client derives the Recent rail from
// these and serves them via getSession, so clicking a recent item loads a stored
// result instead of re-running.
export const intelligenceSessions: import("../../types").IntelligenceSession[] = [
  {
    id: "ri-1",
    mode: "ask",
    query: "How does hybrid retrieval work?",
    preview: "Combines vector and full-text search with RRF reranking.",
    status: "ready",
    updated_at: hoursAgo(2),
    result: {
      answer: answerFixtures.default!.answer,
      citations: answerFixtures.default!.citations,
    },
  },
  {
    id: "ri-2",
    mode: "search",
    query: "pgvector",
    preview: `${searchResults.length} results found`,
    status: "ready",
    updated_at: hoursAgo(5),
    result: {
      results: searchResults,
      total_count: searchResults.length,
      limit: searchResults.length,
      offset: 0,
      search_latency_ms: 142,
    },
  },
];

export const QUARANTINE_IDS = {
  emailPromo: 1001,
  emailMaybe: 1002,
  rssBulk: 1003,
} as const;

// Capture-mode email stream item (id 1001, 1002) + inbox-mode RSS item (1003).
// This proves the quarantine page is NOT mode-scoped.
export const quarantineItems: QuarantineItem[] = [
  {
    ledger_id: QUARANTINE_IDS.emailPromo,
    stream_id: STREAM_IDS.workEmail,
    stream_title: "Work Inbox",
    external_id: "<spam-001@spam.example>",
    subject: "You've won a prize!!! Click here now",
    sender: "prizes@spam.example",
    scores: { promotional: 0.97, spam: 0.88 },
    labels: ["promotional"],
    decided_by_rule: "classifier",
    decided_at: hoursAgo(1),
    message_preview:
      "Congratulations! You have been selected for an exclusive offer. Click the link below to claim your prize.",
  },
  {
    ledger_id: QUARANTINE_IDS.emailMaybe,
    stream_id: STREAM_IDS.workEmail,
    stream_title: "Work Inbox",
    external_id: "<inv-48291@vendor.io>",
    subject: "Invoice #48291 — payment reminder",
    sender: "billing@vendor.io",
    scores: { promotional: 0.62, spam: 0.21 },
    labels: [],
    decided_by_rule: "classifier",
    decided_at: hoursAgo(3),
    message_preview: "This is a reminder that invoice #48291 is due in 3 days. Please process payment at your earliest convenience.",
  },
  {
    ledger_id: QUARANTINE_IDS.rssBulk,
    stream_id: STREAM_IDS.techRss,
    stream_title: "Hacker News",
    external_id: "hn-bulk-42",
    subject: "Ask HN: What newsletters are you subscribed to?",
    sender: null,
    scores: { bulk: 0.75, spam: 0.12 },
    labels: ["informational"],
    decided_by_rule: "bulk",
    decided_at: hoursAgo(5),
    message_preview: "Ask HN: Looking for newsletter recommendations across tech, science, and design.",
  },
];

export function snippetFor(doc: Document): string {
  const summaryText = doc.summary?.summary ?? doc.summary?.abstract;
  if (summaryText) {
    return summaryText.replace(/[*#]/g, "").slice(0, 120);
  }
  if (doc.normalized_content) {
    return doc.normalized_content.replace(/\n/g, " ").slice(0, 120);
  }
  return "";
}

export function streamDocumentIds(): string[] {
  return Object.keys(documents).filter((id) => documents[id]!.stream_id !== null);
}

export function libraryDocumentIds(): string[] {
  return Object.keys(documents);
}
