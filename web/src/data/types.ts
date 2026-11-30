export type DocumentStatus = "pending" | "processing" | "ready" | "failed";

export type LibrarySort = "created_at" | "updated_at" | "source";
export type LibraryOrder = "asc" | "desc";

export type StreamMode = "inbox" | "capture";
export type EmailCaptureStrategy = "starred" | "all";

export interface EmailCaptureConfig {
  strategy: EmailCaptureStrategy;
  initial_backfill_count?: number;
}

export type EmailCaptureUpdate = Pick<EmailCaptureConfig, "strategy"> &
  Partial<Pick<EmailCaptureConfig, "initial_backfill_count">>;

export interface EmailCaptureStatus {
  strategy: EmailCaptureStrategy;
  label: "Starred / Flagged" | "Capture all mail";
  skipped_count: number;
  pending_count: number;
  oldest_skipped_checked_at: string | null;
  most_recent_signal_matched_at: string | null;
}

export type TriageLabel =
  | "urgent"
  | "needs-reply"
  | "promotional"
  | "informational";

export type InboxSegment = "all" | "archived" | "snoozed" | `stream:${string}`;

// Provisional reject-reason vocabulary — easy to revise; defined in one place.
export type RejectReason = "promotional" | "not_relevant" | "spam" | "duplicate" | "other";

export const REJECT_REASONS: { value: RejectReason; label: string }[] = [
  { value: "promotional", label: "Promotional" },
  { value: "not_relevant", label: "Not relevant" },
  { value: "spam", label: "Spam" },
  { value: "duplicate", label: "Duplicate" },
  { value: "other", label: "Other" },
];

export interface QuarantineItem {
  ledger_id: number;
  stream_id: string;
  stream_title: string | null;
  external_id: string;
  subject: string | null;
  sender: string | null;
  scores: Record<string, number>;
  labels: string[];
  decided_by_rule: string;
  decided_at: string;
  message_preview: string | null;
}

export interface QuarantineResponse {
  items: QuarantineItem[];
  cursor: string | null;
}

export interface Capabilities {
  triage: boolean;
  handled_state: boolean;
  dev_streams: boolean;
  graph_viz: boolean;
  associations?: boolean;
}

export interface Bootstrap {
  product_name: string;
  backend_version: string;
  api_version: string;
  capabilities: Capabilities;
  supported_stream_kinds: string[];
}

export interface DocumentSummary {
  abstract: string | null;
  summary: string | null;
}

export interface SourceAnchor {
  part_id?: string;
  start?: number;
  end?: number;
  pointer: string;
  pages?: number[];
  representation?: string;
  transformation?: string;
}

export interface ExtractedObject {
  object_id?: string;
  field_origins?: Record<string, string>;
  values: Record<string, string | null | Record<string, string | null>[]>;
  origin: string;
  trust: string;
  support: Record<string, SourceAnchor[]>;
  unsupported_fields: string[];
  quote_supported: boolean;
  binding_verified: boolean;
  conflicts?: Record<string, { provider: string | null; model: string | null }>;
  missing_identity?: string[];
  field_order?: string[];
  excluded_fields?: Record<string, { value: string; code: string; support: SourceAnchor[] }>;
  excluded_children?: { values: Record<string, string | null>; code: string }[];
  rejection_code?: string;
}

export interface CorrectionOperation {
  kind: "categories" | "add" | "set" | "remove";
  class_id: string;
  target_id?: string;
  values?: Record<string, unknown>;
}
export interface CorrectionRequest {
  interpretation_id: string;
  correction_version: number;
  idempotency_key: string;
  operations?: CorrectionOperation[];
  undo_id?: string;
  extract_added?: boolean;
}
export interface DocumentUnderstanding {
  model_report?: DocumentUnderstanding["report"];
  interpretation_id?: string;
  correction_version?: number;
  summary_stale?: boolean;
  new_analysis_available?: string[];
  needs_review?: string[];
  classes?: { id: string; fields: string[]; children: string | null; child_fields: string[] }[];
  edits?: { id: string; version: number; created_at: string; undone: boolean; undo_id: string | null; classes: string[]; changes?: { kind: string; class_id: string; values: Record<string, unknown>; original: Record<string, unknown> | null }[] }[];

  enabled: boolean;
  evidence_generation: string | null;
  run_id: string | null;
  status: string;
  attempt: number;
  source: {
    title: string;
    structured: Record<string, unknown>;
    parts: { id: string; text: string; author: string | null; timestamp: string | null }[];
    coverage: Record<string, unknown>;
  } | null;
  report: {
    classifier?: { model: string; context: number };
    classification?: {
      status: string;
      labels: Record<string, {
        probability: number | null;
        cutoff: number;
        declared: boolean;
        decision: string;
        aggregation: string;
      }>;
    };
    extraction?: Record<string, {
      status: string;
      empty: boolean;
      objects: ExtractedObject[];
      source_objects: ExtractedObject[];
      rejected_objects?: ExtractedObject[];
    }>;
    entities?: {
      status: string;
      retained_previous?: boolean;
      coverage: { complete: boolean; candidate_limit_reached?: boolean };
      mentions: { object_id?: string; origin?: string; name: string; type: string; role: string | null; evidence: string;
        identity?: { status: string; entity_id?: number }; support?: SourceAnchor[] }[];
      rejected: { name: string | null; reason: string }[];
    };
    summary?: { status: string; partial?: boolean; profiles?: string[] };
    selected_classes?: string[];
    code?: string;
  } | null;
}

export interface Document {
  processing_stage?: "understanding" | null;
  id: string;
  title: string;
  status: DocumentStatus;
  content_type: string;
  normalized_content: string | null;
  summary: DocumentSummary | null;
  source_name: string;
  source_meta: Record<string, unknown>;
  url: string | null;
  stream_id: string | null;
  stream_kind: string | null;
  external_id: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface InboxItem {
  document: Document;
  archived_at: string | null;
  triage_labels: TriageLabel[];
  snippet: string;
  classifier_score?: number;
  decided_by_rule?: string;
  disposition?: "pending" | "admitted" | "rejected";
  snoozed_until?: string | null;
}

export interface InboxResponse {
  items: InboxItem[];
  cursor: string | null;
}

export interface LibraryFilters {
  source_type?: string;
  category?: string;
  status?: DocumentStatus;
  entity?: string;
  from?: string;
  to?: string;
  collection?: string;
  stream_id?: string;
  stream_kind?: string;
  origin?: "stream" | "manual";
  sort?: LibrarySort;
  order?: LibraryOrder;
}

export type QueryScope = Pick<
  LibraryFilters,
  "source_type" | "category" | "status" | "entity" | "from" | "to" | "stream_id" | "stream_kind" | "origin"
>;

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
  identity_scope?: string;
}

export interface EntityDocument {
  document_id: string;
  title: string;
  mention_count: number;
  source_meta: Record<string, unknown>;
  url: string | null;
}

export interface ConnectedEntity {
  entity_id: number;
  name: string;
  entity_type: string;
  shared_document_count: number;
}

export interface EntityTypeGroup {
  entity_type: string;
  entities: EntityResult[];
  total_count: number;
}

export interface ConnectedEntityGroup {
  entity_type: string;
  entities: ConnectedEntity[];
  total_count: number;
}

export interface EntityDetail {
  entity: EntityResult;
  documents: EntityDocument[];
  connected_entities: ConnectedEntityGroup[];
  resolved_from_entity_id: number | null;
  aliases: EntityAlias[];
  curation_events: EntityCurationEvent[];
}

export interface EntityAlias {
  alias_id: number | null;
  canonical_entity_id: number;
  name: string;
  name_key: string;
  entity_type: string;
  created_at: string | null;
  source_entity_id: number | null;
}

export interface EntityCurationEvent {
  event_id: string;
  operation: "merge" | "alias_added" | "alias_removed" | "migration_normalization";
  canonical_entity_id: number | null;
  source_entity_id: number | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface EntityCurationResponse {
  operation: "merge" | "alias_added" | "alias_removed";
  entity: EntityResult;
  alias: EntityAlias | null;
  source_entity_id: number | null;
  affected_document_count: number;
  idempotent: boolean;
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
  content_type: string;
  source_meta: Record<string, unknown>;
}

export interface SearchResponse {
  results: SearchResult[];
  total_count: number;
  limit: number;
  offset: number;
  search_latency_ms: number;
}

export interface CitedChunk {
  document_id: string;
  title: string;
  summary: string;
  /** Anchor metadata used to scroll the detail pane to the cited chunk. */
  chunk_id?: number | null;
  section_path?: string | null;
  page?: number | null;
  order?: number | null;
  text?: string | null;
}

export interface AnswerResponse {
  answer: string;
  citations: CitedChunk[];
}

export type IntelligenceMode = "ask" | "search" | "chat";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  status?: "pending" | "processing" | "ready" | "failed" | "cancelled";
  error?: string | null;
  citations?: CitedChunk[];
  tool_trace?: Array<{
    tool_name: string;
    scheduled_read?: boolean;
    ok?: boolean;
    arguments: Record<string, unknown>;
    returned_document_ids: string[];
  }> | null;
  created_at?: string | null;
  turn_id?: string | null;
}

export interface ChatResponse {
  message: ChatMessage;
}

export interface ChatConversation {
  profile_id?: string | null;
  model_label?: string | null;
  id: string;
  title: string;
  preview: string;
  status: "processing" | "ready" | "failed" | "cancelled";
  created_at: string;
  updated_at: string;
  messages: ChatMessage[];
  active_turn?: ChatTurn | null;
}

export type ChatTurnStatus =
  | "queued"
  | "running"
  | "cancel_requested"
  | "succeeded"
  | "failed"
  | "cancelled";

export interface ChatTurn {
  profile_id?: string | null;
  id: string;
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
  status: ChatTurnStatus;
  attempt: number;
  event_sequence: number;
  phase: string;
  assistant_draft: string;
  error_code: string | null;
  error: string | null;
  deadline_at: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
}

export interface ChatTurnSubmission {
  turn: ChatTurn;
  conversation: ChatConversation;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}

export interface SendChatMessageResponse {
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  conversation: ChatConversation;
}

export type ChatPhase = "planning" | "calling_tool" | "finalizing";

export type ChatStreamEvent =
  | {
      event: "message_started";
      sequence?: number;
      data: {
        conversation: ChatConversation;
        user_message: ChatMessage;
        assistant_message?: ChatMessage;
        turn?: ChatTurn;
      };
    }
  | {
      event: "phase";
      sequence?: number;
      data: {
        phase: ChatPhase;
      };
    }
  | {
      event: "turn_queued" | "turn_running" | "retry_scheduled" | "turn_cancel_requested";
      sequence?: number;
      data: Record<string, unknown>;
    }
  | {
      event: "thinking_started";
      sequence?: number;
      data: Record<string, never>;
    }
  | {
      event: "thinking_delta";
      sequence?: number;
      data: {
        content: string;
      };
    }
  | {
      event: "tool_call_started" | "tool_call_failed";
      sequence?: number;
      data: {
        tool_name: string | null;
        arguments: Record<string, unknown> | null;
      };
    }
  | {
      event: "tool_call_completed";
      sequence?: number;
      data: {
        tool_name: string | null;
        arguments: Record<string, unknown> | null;
        returned_document_ids: string[];
      };
    }
  | {
      event: "assistant_delta";
      sequence?: number;
      data: {
        content: string;
      };
    }
  | {
      event: "assistant_snapshot";
      sequence?: number;
      data: {
        content: string;
      };
    }
  | {
      event: "message_completed" | "message_failed" | "message_cancelled";
      sequence?: number;
      data: {
        turn: ChatTurn;
        conversation: ChatConversation;
        user_message: ChatMessage;
        assistant_message: ChatMessage;
      };
    };

export type IntelligenceStatus = "pending" | "processing" | "ready" | "failed" | "cancelled";

/** Stored payload for a ready ask session. */
export interface AskSessionResult {
  answer: string;
  citations: CitedChunk[];
}

/** Stored payload for a ready search session. */
export type SearchSessionResult = SearchResponse;

export type IntelligenceSessionResult = AskSessionResult | SearchSessionResult;

/** A full intelligence session: an async ask/search job with status and result. */
export interface IntelligenceSession {
  id: string;
  mode: IntelligenceMode;
  query: string;
  scope?: QueryScope;
  preview: string;
  status: IntelligenceStatus;
  result?: IntelligenceSessionResult | null;
  error?: string | null;
  updated_at: string;
}

export interface RecentIntelligenceItem {
  id: string;
  mode: IntelligenceMode;
  /** The query — shown as the item title. */
  query: string;
  /** One-line preview of the result. */
  preview: string;
  status: IntelligenceStatus;
  updated_at: string;
}

export interface Stream {
  id: string;
  kind: string;
  mode: StreamMode;
  url: string;
  title: string | null;
  enabled: boolean;
  poll_interval_seconds: number;
  last_polled_at: string | null;
  last_success_at: string | null;
  consecutive_failures: number;
  last_error: string | null;
  retry_at?: string | null;
  created_at: string;
  config: Record<string, unknown> | null;
  /** Selected Plaid account labels in selection order. Older servers may omit this field. */
  selected_accounts?: { name: string; last_four: string | null }[] | null;
  capture_status?: EmailCaptureStatus | null;
  sync_status?: "idle" | "queued" | "running" | "completed" | "failed" | "disabled" | null;
  sync_coverage?: {
    history_start?: string | null;
    checked_before?: string | null;
    scan_in_progress: boolean;
    next_page?: number;
    accounts?: { id: string; name: string; error?: string | null; checked_before?: string | null; update_status?: string | null;
      ledger_balance?: string | null; available_balance?: string | null;
      currency?: string | null; balance_checked_at?: string | null }[] | null;
  } | null;
}

export interface PlaidSetup {
  id: string;
  status: "pending" | "discovering" | "select_accounts" | "saving" | "completed" | "failed" | "cancelled" | "expired";
  stream_id: string | null;
  accounts: {
    id: string;
    name: string | null;
    type: string;
    subtype: string | null;
    last_four: string | null;
    currency: string | null;
  }[];
}

export interface DataClientError {
  code: string;
  message: string;
}


export type ActivityCategory = "sync" | "processing" | "scheduled_ai";
export type ActivityStatus = "queued" | "running" | "succeeded" | "failed" | "skipped" | "interrupted" | "cancelled";

export interface ActivityEvent {
  id: string;
  run_id: string;
  category: ActivityCategory;
  status: ActivityStatus;
  stage: string;
  title: string;
  message: string;
  occurred_at: string;
  duration_ms: number | null;
  stream_id: string | null;
  document_id: string | null;
  source_name: string | null;
  document_title: string | null;
  counts: Record<string, number>;
}

export interface ActivityFilters {
  run_id?: string;
  category?: ActivityCategory;
  status?: ActivityStatus;
  before?: string;
  limit?: number;
}

export interface ActivityResponse {
  items: ActivityEvent[];
  next_cursor: string | null;
  active: ActivityEvent[];
  observed_at: string;
  history_started_at: string | null;
  worker_status: "online" | "offline" | "unknown";
}

export type ConnectionState = "suggested" | "confirmed" | "needs_review" | "rejected" | "deferred";
export type ConnectionAction = "confirm" | "reject" | "defer" | "revoke" | "restore";
export interface ConnectionReview {
  action: ConnectionAction;
  input_hash: string;
  review_version: number;
  idempotency_key: string;
  defer_until?: string;
}
export interface ConnectionParticipant {
  role: string;
  document_id: string;
  object_revision_id: string;
  object_key: string;
  source_title: string;
  details: Record<string, string | null | Record<string, string | null>[]>;
  event: { status: string | null; times: { role: string; value: string }[]; scope: string | null; reference: string | null };
  observed_at: string;
  passages: { field: string; text: string; anchor: SourceAnchor }[];
  saved_fields: string[];
  detail_limits?: Record<string, { shown: number; total: number }>;
}
export interface DocumentConnection {
  id: string;
  builder_id: string;
  label: string;
  predicate: string;
  version: number;
  input_hash: string;
  review_version: number;
  status: ConnectionState;
  applicable: boolean;
  comparison: { kind: "reference" | "similarity"; reasons: string[]; contradictions: string[]; missing: string[] };
  created_at: string;
  confirmation: { decision_id: string; origin: "user"; policy?: null }
    | { decision_id: string; origin: "rule"; policy: { id: string; label: string; revision: number; fingerprint: string } }
    | null;
  defer_until: string | null;
  participants: ConnectionParticipant[];
  previous_decision?: { action: string; at: string } | null;
}
export interface ConnectionPage {
  enabled: boolean;
  items: DocumentConnection[];
  cursor: string | null;
  in_cohort?: boolean;
  visible_limit?: boolean;
  coverage?: { status?: string; objects?: number; indexed_objects?: number; pending: number; candidate_limit: boolean; pilot_limit: boolean; missing: string[]; missing_scope?: number; ambiguous_identity?: number; stale_classes?: number };
}
