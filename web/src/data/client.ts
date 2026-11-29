import type {
  ActivityFilters,
  ActivityResponse,
  Bootstrap,
  Capabilities,
  ChatConversation,
  ChatStreamEvent,
  ChatTurn,
  ChatTurnSubmission,
  ChatMessage,
  ChatResponse,
  Document,
  DocumentUnderstanding,
  DocumentConnection,
  ConnectionPage,
  ConnectionReview,
  CorrectionRequest,
  DocumentLink,
  EntityDetail,
  EntityCurationResponse,
  EntityResult,
  EntityTypeGroup,
  EmailCaptureConfig,
  EmailCaptureUpdate,
  InboxResponse,
  InboxSegment,
  IntelligenceMode,
  IntelligenceSession,
  LibraryFilters,
  QueryScope,
  LibraryResponse,
  QuarantineItem,
  QuarantineResponse,
  RecentIntelligenceItem,
  SearchResponse,
  SendChatMessageResponse,
  Stream,
  StreamMode,
} from "./types";

export interface DataClient {
  modelSettings: import("./modelSettings").ModelSettingsApi | null;
  schedules: import("./schedules").SchedulesApi | null;
  getActivity(filters?: ActivityFilters, signal?: AbortSignal): Promise<ActivityResponse>;
  bootstrap(signal?: AbortSignal): Promise<Bootstrap>;
  capabilities(): Promise<Capabilities>;
  inbox(
    segment: InboxSegment,
    stream?: string,
    cursor?: string,
    label?: string,
  ): Promise<InboxResponse>;
  library(filters: LibraryFilters, cursor?: string): Promise<LibraryResponse>;
  getDocument(id: string): Promise<Document>;
  getDocumentUnderstanding(id: string, includeRaw?: boolean): Promise<DocumentUnderstanding>;
  correctDocumentUnderstanding(id: string, request: CorrectionRequest): Promise<Partial<DocumentUnderstanding>>;
  retryDocumentUnderstanding(id: string, stage?: "all" | "extraction" | "summary" | "entities"): Promise<{ run_id: string; status: string }>;
  getDocumentEntities(id: string): Promise<EntityResult[]>;
  getDocumentLinks(id: string): Promise<DocumentLink[]>;
  reprocessDocument(id: string): Promise<Document>;
  deleteDocument(id: string): Promise<void>;
  search(query: string, limit: number, offset?: number, scope?: QueryScope): Promise<SearchResponse>;
  createSession(mode: IntelligenceMode, query: string, scope?: QueryScope): Promise<IntelligenceSession>;
  getSession(id: string): Promise<IntelligenceSession>;
  redoSession(id: string): Promise<IntelligenceSession>;
  chat(messages: ChatMessage[], sourceType?: string): Promise<ChatResponse>;
  createChatConversation(message: string): Promise<ChatConversation>;
  getChatConversation(id: string): Promise<ChatConversation>;
  streamChatMessage(
    conversationId: string | null,
    message: string,
    onEvent: (event: ChatStreamEvent) => void,
    profileId?: string,
  ): Promise<void>;
  getChatTurn(turnId: string): Promise<ChatTurn>;
  resumeChatTurn(
    turnId: string,
    onEvent: (event: ChatStreamEvent) => void,
    afterSequence?: number,
    signal?: AbortSignal,
  ): Promise<void>;
  cancelChatTurn(turnId: string): Promise<ChatTurnSubmission>;
  retryChatTurn(turnId: string): Promise<ChatTurnSubmission>;
  sendChatMessage(conversationId: string, message: string): Promise<SendChatMessageResponse>;
  retryChatMessage(conversationId: string, messageId: string): Promise<SendChatMessageResponse>;
  getRecentIntelligence(): Promise<RecentIntelligenceItem[]>;
  getEntities(query?: string, type?: string, limit?: number): Promise<EntityTypeGroup[]>;
  getEntity(id: number): Promise<EntityDetail>;
  addEntityAlias(entityId: number, name: string): Promise<EntityCurationResponse>;
  removeEntityAlias(entityId: number, aliasId: number): Promise<EntityCurationResponse>;
  mergeEntities(
    sourceId: number,
    targetEntityId: number,
    idempotencyKey?: string,
  ): Promise<EntityCurationResponse>;
  getStreams(): Promise<Stream[]>;
  addStream(data: {
    kind: string;
    url: string;
    title?: string;
    config?: Record<string, unknown>;
    mode?: StreamMode;
  }): Promise<Stream>;
  addEmailStream(data: {
    host: string;
    port?: number;
    username: string;
    password: string;
    mailboxes?: string;
    mode?: StreamMode;
    email_capture?: EmailCaptureConfig;
  }): Promise<Stream>;
  addGithubStream(data: {
    owner_repo: string;
    token: string;
    mode?: StreamMode;
  }): Promise<Stream>;
  addJiraStream(data: {
    site_url: string;
    project: string;
    email: string;
    token: string;
    jql?: string;
    mode?: StreamMode;
  }): Promise<Stream>;
  addPrivacyStream(data: {
    token: string;
    environment: "live";
    history_start: string;
  }): Promise<Stream>;
  getPlaidConfig(): Promise<{ configured: boolean; environment: "sandbox" | "production" }>;
  startPlaidSetup(data: { stream_id?: string }): Promise<{ id: string; url: string; expires_in_seconds: number }>;
  getPlaidSetup(id: string): Promise<import("./types").PlaidSetup>;
  activatePlaidSetup(id: string, accountIds: string[]): Promise<Stream>;
  cancelPlaidSetup(id: string): Promise<void>;
  startSlackOAuth(): Promise<{ authorize_url: string }>;
  selectSlackChannels(
    id: string,
    data: { channel_ids: string[]; mode?: StreamMode },
  ): Promise<Stream>;
  updateStream(
    id: string,
    data: { enabled?: boolean; poll_interval_seconds?: number; mode?: StreamMode },
  ): Promise<Stream>;
  updateEmailCapture(id: string, data: EmailCaptureUpdate): Promise<Stream>;
  deleteStream(id: string): Promise<void>;
  pollStream(id: string): Promise<Stream>;
  ingestUrl(url: string, title?: string): Promise<Document>;
  ingestNote(title: string, content: string): Promise<Document>;
  ingestFile(file: File): Promise<Document>;
  archiveInboxItem(id: string): Promise<void>;
  unarchiveInboxItem(id: string): Promise<void>;
  archiveInboxItems(ids: string[]): Promise<string[]>;
  unarchiveInboxItems(ids: string[]): Promise<string[]>;
  snoozeInboxItem(id: string, until: string, expectedUntil: string | null): Promise<string>;
  cancelInboxSnooze(id: string, expectedUntil: string): Promise<void>;
  listQuarantine(stream?: string, cursor?: string): Promise<QuarantineResponse>;
  getQuarantineItem(ledgerId: number): Promise<QuarantineItem>;
  admitQuarantined(ledgerId: number): Promise<void>;
  rejectQuarantined(ledgerId: number, reason: string): Promise<void>;
  unrejectQuarantined(ledgerId: number): Promise<void>;
  getConnections(state?: string, cursor?: string): Promise<ConnectionPage>;
  getDocumentConnections(id: string, cursor?: string): Promise<ConnectionPage>;
  refreshConnections(id: string): Promise<{ queued: boolean }>;
  reviewConnection(id: string, request: ConnectionReview): Promise<DocumentConnection>;
  getProcessingQueue(): Promise<Document[]>;
}
