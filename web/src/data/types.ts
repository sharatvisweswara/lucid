export type DocumentStatus = "pending" | "processing" | "ready" | "failed";

export type HandledState = "unread" | "read" | "archived";

export type TriageLabel =
  | "urgent"
  | "needs-reply"
  | "promotional"
  | "informational";

export type InboxSegment = "all" | "quarantine" | `stream:${string}`;

export interface Capabilities {
  triage: boolean;
  handled_state: boolean;
  dev_streams: boolean;
  graph_viz: boolean;
}

export interface DocumentSummary {
  content: string;
}

export interface Document {
  id: string;
  title: string;
  status: DocumentStatus;
  content_type: string;
  normalized_content: string | null;
  summary: DocumentSummary | null;
  source_name: string;
  source_meta: Record<string, unknown>;
  stream_id: string | null;
  stream_kind: string | null;
  external_id: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface InboxItem {
  document: Document;
  handled_state: HandledState;
  triage_labels: TriageLabel[];
  snippet: string;
  classifier_score?: number;
  disposition?: "pending" | "admitted" | "rejected";
}

export interface InboxResponse {
  items: InboxItem[];
  cursor: string | null;
}

export interface LibraryFilters {
  source_type?: string;
  status?: DocumentStatus;
  entity?: string;
  from?: string;
  to?: string;
  collection?: string;
}

export interface LibraryResponse {
  items: Document[];
  cursor: string | null;
}

export interface EntityResult {
  entity_id: number;
  name: string;
  entity_type: string;
  description: string | null;
  document_count: number;
}

export interface EntityDocument {
  document_id: string;
  title: string;
  mention_count: number;
  source_meta: Record<string, unknown>;
}

export interface ConnectedEntity {
  entity_id: number;
  name: string;
  entity_type: string;
  shared_document_count: number;
}

export interface EntityDetail {
  entity: EntityResult;
  documents: EntityDocument[];
  connected_entities: ConnectedEntity[];
}

export interface DocumentLink {
  link_id: number;
  other_document_id: string;
  other_title: string;
  link_type: string;
  direction: "outgoing" | "incoming";
  score: number | null;
  evidence: string | null;
}

export interface SearchResult {
  document_id: string;
  title: string;
  score: number;
  best_chunk: string;
  summary: string;
  source_name: string;
  source_meta: Record<string, unknown>;
}

export interface CitedChunk {
  chunk_id: number;
  document_id: string;
  title: string;
  snippet: string;
  section_path: string | null;
  page: number | null;
}

export interface AnswerResponse {
  answer: string;
  citations: CitedChunk[];
}

export interface Stream {
  id: string;
  kind: string;
  url: string;
  title: string | null;
  enabled: boolean;
  poll_interval_seconds: number;
  last_polled_at: string | null;
  last_success_at: string | null;
  consecutive_failures: number;
  last_error: string | null;
  created_at: string;
}

export interface AppSettings {
  stream_poll_interval_seconds: number;
  stream_backfill_count: number;
  stream_failure_threshold: number;
  embedding_model: string;
  llm_model: string;
  embedding_base_url: string;
  llm_base_url: string;
}

export interface DataClientError {
  code: string;
  message: string;
}
