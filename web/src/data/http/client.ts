import { idempotencyKey } from "../requestKey";
import { createModelSettingsApi } from "../modelSettings";
import { createSchedulesApi } from "../schedules";
import type { DataClient } from "../client";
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
  EmailCaptureConfig,
  EmailCaptureUpdate,
  EntityDetail,
  EntityCurationResponse,
  EntityResult,
  EntityTypeGroup,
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
} from "../types";

interface ApiError {
  code: string;
  message: string;
  status?: number;
}

function buildApiError(code: string, message: string, status?: number): ApiError {
  const error = new Error(message) as Error & ApiError;
  error.code = code;
  if (status !== undefined) error.status = status;
  return error;
}

async function parseApiError(response: Response, path: string): Promise<ApiError> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    return buildApiError(
      "parse_error",
      `Non-JSON response from ${path} (status ${response.status})`,
      response.status,
    );
  }
  const errBody = body as { error?: { code?: string; message?: string } };
  const apiErr = errBody?.error;
  return buildApiError(
    apiErr?.code ?? String(response.status),
    apiErr?.message ?? response.statusText,
    response.status,
  );
}

async function apiFetch<T>(baseUrl: string, path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...options,
      headers:
        options.body instanceof FormData
          ? options.headers
          : { "Content-Type": "application/json", ...options.headers },
    });
  } catch (err) {
    throw buildApiError("network_error", String(err));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  if (!response.ok) {
    throw await parseApiError(response, path);
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw buildApiError(
      "parse_error",
      `Non-JSON response from ${path} (status ${response.status})`,
      response.status,
    );
  }

  return body as T;
}

function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

function parseChatStreamFrame(frame: string): ChatStreamEvent | null {
  let eventName: string | null = null;
  let sequence: number | undefined;
  const dataLines: string[] = [];

  for (const rawLine of frame.split(/\r?\n/)) {
    if (rawLine.startsWith("event:")) {
      eventName = rawLine.slice("event:".length).trim();
    } else if (rawLine.startsWith("id:")) {
      const parsed = Number(rawLine.slice("id:".length).trim());
      if (Number.isInteger(parsed) && parsed >= 0) sequence = parsed;
    } else if (rawLine.startsWith("data:")) {
      dataLines.push(rawLine.slice("data:".length).trimStart());
    }
  }

  if (!eventName || dataLines.length === 0) return null;
  return {
    event: eventName,
    sequence,
    data: JSON.parse(dataLines.join("\n")),
  } as ChatStreamEvent;
}

export async function readChatEventStream(
  response: Response,
  onEvent: (event: ChatStreamEvent) => void,
): Promise<{ lastSequence: number; terminal: boolean }> {
  if (!response.body) {
    throw buildApiError("stream_error", "Streaming response body is unavailable.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let lastSequence = 0;
  let terminal = false;

  const emit = (event: ChatStreamEvent) => {
    lastSequence = event.sequence ?? lastSequence;
    terminal =
      terminal ||
      event.event === "message_completed" ||
      event.event === "message_failed" ||
      event.event === "message_cancelled";
    onEvent(event);
  };

  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const parsed = parseChatStreamFrame(frame);
      if (parsed) emit(parsed);
      boundary = buffer.indexOf("\n\n");
    }

    if (done) break;
  }

  const trailing = parseChatStreamFrame(buffer.trim());
  if (trailing) emit(trailing);
  return { lastSequence, terminal };
}

async function reconnectDelay(signal?: AbortSignal): Promise<void> {
  await new Promise<void>((resolve, reject) => {
    const onAbort = () => {
      globalThis.clearTimeout(timeout);
      reject(signal?.reason ?? new DOMException("Aborted", "AbortError"));
    };
    const timeout = globalThis.setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, 750);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

function isRetryableTransportError(error: unknown): boolean {
  const code = (error as Partial<ApiError>)?.code;
  return code === "network_error" || (Number(code) >= 500 && Number(code) <= 599);
}

async function followChatTurn(
  baseUrl: string,
  turnId: string,
  onEvent: (event: ChatStreamEvent) => void,
  afterSequence = 0,
  signal?: AbortSignal,
): Promise<void> {
  let cursor = afterSequence;

  while (!signal?.aborted) {
    const path = `/intelligence/chat/turns/${turnId}/events`;
    let response: Response;
    try {
      response = await fetch(`${baseUrl}${path}${qs({ after: cursor })}`, {
        headers: {
          Accept: "text/event-stream",
          ...(cursor > 0 ? { "Last-Event-ID": String(cursor) } : {}),
        },
        signal,
      });
    } catch (error) {
      if (signal?.aborted) throw error;
      await reconnectDelay(signal);
      continue;
    }

    if (!response.ok) {
      if (response.status >= 500) {
        await reconnectDelay(signal);
        continue;
      }
      throw await parseApiError(response, path);
    }

    let result: Awaited<ReturnType<typeof readChatEventStream>>;
    try {
      result = await readChatEventStream(response, (event) => {
        cursor = event.sequence ?? cursor;
        onEvent(event);
      });
    } catch (error) {
      if (signal?.aborted) throw error;
      await reconnectDelay(signal);
      continue;
    }
    cursor = Math.max(cursor, result.lastSequence);
    if (result.terminal) return;
    let turn: ChatTurn;
    try {
      turn = await apiFetch<ChatTurn>(
        baseUrl,
        `/intelligence/chat/turns/${turnId}`,
      );
    } catch (error) {
      if (!isRetryableTransportError(error)) throw error;
      await reconnectDelay(signal);
      continue;
    }
    if (["succeeded", "failed", "cancelled"].includes(turn.status)) {
      // The status can become terminal between fetching the conversation and
      // connecting. Rewind exactly one event so the terminal payload is
      // delivered without replaying an earlier failed attempt.
      cursor = Math.max(0, turn.event_sequence - 1);
      continue;
    }
    await reconnectDelay(signal);
  }

  throw signal?.reason ?? new DOMException("Aborted", "AbortError");
}

export function createHttpDataClient(backendOrigin: string): DataClient {
  const baseUrl = `${backendOrigin.replace(/\/$/, "")}/api`;

  return {
    modelSettings: createModelSettingsApi((path, init) => apiFetch(baseUrl, path, init)),
    schedules: createSchedulesApi((path, init) => apiFetch(baseUrl, path, init)),
    bootstrap(signal?: AbortSignal): Promise<Bootstrap> {
      return apiFetch<Bootstrap>(baseUrl, "/bootstrap", { signal });
    },

    capabilities(): Promise<Capabilities> {
      return apiFetch<Capabilities>(baseUrl, "/capabilities");
    },

    inbox(
      segment: InboxSegment,
      _stream?: string,
      cursor?: string,
      label?: string,
    ): Promise<InboxResponse> {
      let segParam: string | undefined;
      let streamParam: string | undefined;

      if (segment === "archived" || segment === "snoozed") {
        segParam = "archived";
      } else if (segment.startsWith("stream:")) {
        streamParam = segment.slice("stream:".length);
      } else {
        segParam = "all";
      }

      return apiFetch<InboxResponse>(
        baseUrl,
        `/inbox${qs({ segment: segParam, stream: streamParam, cursor, label })}`,
      );
    },

  library(filters: LibraryFilters, cursor?: string): Promise<LibraryResponse> {
    return apiFetch<LibraryResponse>(
      baseUrl,
      `/library${qs({
        source_type: filters.source_type,
        category: filters.category,
        status: filters.status,
        entity: filters.entity,
        from: filters.from,
        to: filters.to,
        stream_id: filters.stream_id,
        stream_kind: filters.stream_kind,
        origin: filters.origin,
        sort: filters.sort,
        order: filters.order,
        cursor,
      })}`,
    );
  },

  getDocument(id: string): Promise<Document> {
    return apiFetch<Document>(baseUrl, `/documents/${id}`);
  },

  getDocumentUnderstanding(id: string, includeRaw = false): Promise<DocumentUnderstanding> {
    return apiFetch<DocumentUnderstanding>(baseUrl, `/documents/${id}/understanding${qs(includeRaw ? { include_raw: true } : {})}`);
  },

  retryDocumentUnderstanding(id: string, stage: "all" | "extraction" | "summary" | "entities" = "all"): Promise<{ run_id: string; status: string }> {
    return apiFetch(baseUrl, `/documents/${id}/understanding/retry${qs({ stage })}`, { method: "POST" });
  },

  correctDocumentUnderstanding(id: string, request: CorrectionRequest): Promise<Partial<DocumentUnderstanding>> {
    return apiFetch(baseUrl, `/documents/${id}/understanding/corrections`, { method: "POST", body: JSON.stringify(request) });
  },

  getDocumentEntities(id: string): Promise<EntityResult[]> {
    return apiFetch<EntityResult[]>(baseUrl, `/documents/${id}/entities`);
  },

  getDocumentLinks(id: string): Promise<DocumentLink[]> {
    return apiFetch<DocumentLink[]>(baseUrl, `/documents/${id}/links`);
  },

  reprocessDocument(id: string): Promise<Document> {
    return apiFetch<Document>(baseUrl, `/documents/${id}/reprocess`, { method: "POST" });
  },

  async deleteDocument(id: string): Promise<void> {
    await apiFetch<unknown>(baseUrl, `/documents/${id}`, { method: "DELETE" });
  },

  search(query: string, limit: number, offset = 0, scope?: QueryScope): Promise<SearchResponse> {
    return apiFetch<SearchResponse>(baseUrl, "/search", {
      method: "POST",
      body: JSON.stringify({ query, limit, offset, scope }),
    });
  },

  createSession(mode: IntelligenceMode, query: string, scope?: QueryScope): Promise<IntelligenceSession> {
    return apiFetch<IntelligenceSession>(baseUrl, "/intelligence/sessions", {
      method: "POST",
      body: JSON.stringify({ mode, query, scope }),
    });
  },

  getSession(id: string): Promise<IntelligenceSession> {
    return apiFetch<IntelligenceSession>(baseUrl, `/intelligence/sessions/${id}`);
  },

  redoSession(id: string): Promise<IntelligenceSession> {
    return apiFetch<IntelligenceSession>(baseUrl, `/intelligence/sessions/${id}/redo`, {
      method: "POST",
    });
  },

  chat(messages: ChatMessage[], sourceType?: string): Promise<ChatResponse> {
    return apiFetch<ChatResponse>(baseUrl, "/intelligence/chat", {
      method: "POST",
      body: JSON.stringify({ messages, source_type: sourceType }),
    });
  },

  createChatConversation(message: string): Promise<ChatConversation> {
    return apiFetch<ChatConversation>(baseUrl, "/intelligence/chat/conversations", {
      method: "POST",
      body: JSON.stringify({ message }),
    });
  },

  getChatConversation(id: string): Promise<ChatConversation> {
    return apiFetch<ChatConversation>(baseUrl, `/intelligence/chat/conversations/${id}`);
  },

    async streamChatMessage(
      conversationId: string | null,
      message: string,
      onEvent: (event: ChatStreamEvent) => void,
      profileId?: string,
    ): Promise<void> {
      const key = idempotencyKey();
      let submission: ChatTurnSubmission | undefined;
      for (let attempt = 0; attempt < 3 && !submission; attempt += 1) {
        try {
          submission = await apiFetch<ChatTurnSubmission>(
            baseUrl,
            "/intelligence/chat/turns",
            {
              method: "POST",
              headers: { "Idempotency-Key": key },
              body: JSON.stringify({ conversation_id: conversationId, message, ...(!conversationId && profileId ? {profile_id: profileId} : {}) }),
            },
          );
        } catch (error) {
          if (!isRetryableTransportError(error) || attempt === 2) throw error;
          await reconnectDelay();
        }
      }
      if (!submission) throw buildApiError("network_error", "Chat submission failed.");
      onEvent({
        event: "message_started",
        data: {
          turn: submission.turn,
          conversation: submission.conversation,
          user_message: submission.user_message,
          assistant_message: submission.assistant_message,
        },
      });
      await followChatTurn(
        baseUrl,
        submission.turn.id,
        onEvent,
        submission.turn.event_sequence,
      );
    },

  getChatTurn(turnId: string): Promise<ChatTurn> {
    return apiFetch<ChatTurn>(baseUrl, `/intelligence/chat/turns/${turnId}`);
  },

  resumeChatTurn(
    turnId: string,
    onEvent: (event: ChatStreamEvent) => void,
    afterSequence = 0,
    signal?: AbortSignal,
  ): Promise<void> {
    return followChatTurn(baseUrl, turnId, onEvent, afterSequence, signal);
  },

  cancelChatTurn(turnId: string): Promise<ChatTurnSubmission> {
    return apiFetch<ChatTurnSubmission>(
      baseUrl,
      `/intelligence/chat/turns/${turnId}/cancel`,
      { method: "POST" },
    );
  },

  retryChatTurn(turnId: string): Promise<ChatTurnSubmission> {
    return apiFetch<ChatTurnSubmission>(
      baseUrl,
      `/intelligence/chat/turns/${turnId}/retry`,
      { method: "POST" },
    );
  },

  sendChatMessage(conversationId: string, message: string): Promise<SendChatMessageResponse> {
    return apiFetch<SendChatMessageResponse>(
      baseUrl,
      `/intelligence/chat/conversations/${conversationId}/messages`,
      {
        method: "POST",
        body: JSON.stringify({ message }),
      },
    );
  },

  retryChatMessage(conversationId: string, messageId: string): Promise<SendChatMessageResponse> {
    return apiFetch<SendChatMessageResponse>(
      baseUrl,
      `/intelligence/chat/conversations/${conversationId}/messages/${messageId}/retry`,
      { method: "POST" },
    );
  },

  getRecentIntelligence(): Promise<RecentIntelligenceItem[]> {
    return apiFetch<RecentIntelligenceItem[]>(baseUrl, "/intelligence/recent");
  },

  getEntities(query?: string, type?: string, limit?: number): Promise<EntityTypeGroup[]> {
    return apiFetch<EntityTypeGroup[]>(baseUrl, `/entities${qs({ query, type, limit })}`);
  },

  getEntity(id: number): Promise<EntityDetail> {
    return apiFetch<EntityDetail>(baseUrl, `/entities/${id}`);
  },

  addEntityAlias(entityId: number, name: string): Promise<EntityCurationResponse> {
    return apiFetch<EntityCurationResponse>(baseUrl, `/entities/${entityId}/aliases`, {
      method: "POST",
      body: JSON.stringify({ name }),
    });
  },

  removeEntityAlias(entityId: number, aliasId: number): Promise<EntityCurationResponse> {
    return apiFetch<EntityCurationResponse>(baseUrl, `/entities/${entityId}/aliases/${aliasId}`, {
      method: "DELETE",
    });
  },

  mergeEntities(
    sourceId: number,
    targetEntityId: number,
    idempotencyKey?: string,
  ): Promise<EntityCurationResponse> {
    return apiFetch<EntityCurationResponse>(baseUrl, `/entities/${sourceId}/merge`, {
      method: "POST",
      headers:
        idempotencyKey !== undefined ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify({ target_entity_id: targetEntityId }),
    });
  },

  getStreams(): Promise<Stream[]> {
    return apiFetch<Stream[]>(baseUrl, "/streams");
  },

  addStream(data: {
    kind: string;
    url: string;
    title?: string;
    config?: Record<string, unknown>;
    mode?: StreamMode;
  }): Promise<Stream> {
    return apiFetch<Stream>(baseUrl, "/streams", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

    addEmailStream(data: {
      host: string;
      port?: number;
      username: string;
      password: string;
      mailboxes?: string;
      mode?: StreamMode;
      email_capture?: EmailCaptureConfig;
    }): Promise<Stream> {
      return apiFetch<Stream>(baseUrl, "/streams/email", {
        method: "POST",
        body: JSON.stringify(data),
      });
    },

    addGithubStream(data: {
      owner_repo: string;
      token: string;
      mode?: StreamMode;
    }): Promise<Stream> {
      return apiFetch<Stream>(baseUrl, "/streams/github", {
        method: "POST",
        body: JSON.stringify(data),
      });
    },

  addJiraStream(data: {
      site_url: string;
      project: string;
      email: string;
      token: string;
      jql?: string;
      mode?: StreamMode;
    }): Promise<Stream> {
      return apiFetch<Stream>(baseUrl, "/streams/jira", {
        method: "POST",
        body: JSON.stringify(data),
      });
    },

  addPrivacyStream(data): Promise<Stream> {
    return apiFetch<Stream>(baseUrl, "/streams/privacy", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  getPlaidConfig() {
    return apiFetch(baseUrl, "/streams/plaid/config");
  },
  async startPlaidSetup(data) {
    const result = await apiFetch<{ id: string; url: string; expires_in_seconds: number }>(baseUrl, "/streams/plaid/connect", {
      method: "POST", body: JSON.stringify(data),
    });
    const target = new URL(result.url, baseUrl);
    if (target.origin !== new URL(baseUrl).origin || target.pathname !== "/api/streams/plaid/browser/enroll" || target.search || target.username || target.password || !target.hash) {
      throw new Error("Bank connection link is invalid. Start again.");
    }
    return { ...result, url: target.href };
  },
  getPlaidSetup(id) {
    return apiFetch(baseUrl, `/streams/plaid/connect/${id}`);
  },
  activatePlaidSetup(id, accountIds) {
    return apiFetch(baseUrl, `/streams/plaid/connect/${id}/activate`, {
      method: "POST", body: JSON.stringify({ account_ids: accountIds }),
    });
  },
  async cancelPlaidSetup(id) {
    await apiFetch(baseUrl, `/streams/plaid/connect/${id}`, { method: "DELETE" });
  },

  startSlackOAuth(): Promise<{ authorize_url: string }> {
    return apiFetch<{ authorize_url: string }>(baseUrl, "/streams/slack/oauth/start", {
      method: "POST",
    });
  },

  selectSlackChannels(
    id: string,
    data: { channel_ids: string[]; mode?: StreamMode },
  ): Promise<Stream> {
    return apiFetch<Stream>(baseUrl, `/streams/${id}/slack-channels`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  updateStream(
    id: string,
    data: { enabled?: boolean; poll_interval_seconds?: number; mode?: StreamMode },
  ): Promise<Stream> {
    return apiFetch<Stream>(baseUrl, `/streams/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  updateEmailCapture(id: string, data: EmailCaptureUpdate): Promise<Stream> {
    return apiFetch<Stream>(baseUrl, `/streams/${id}/email-capture`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  async deleteStream(id: string): Promise<void> {
    await apiFetch<unknown>(baseUrl, `/streams/${id}`, { method: "DELETE" });
  },

  pollStream(id: string): Promise<Stream> {
    return apiFetch<Stream>(baseUrl, `/streams/${id}/poll`, { method: "POST" });
  },

  async ingestUrl(url: string, _title?: string): Promise<Document> {
    const r = await apiFetch<{ id: string; status: string }>(baseUrl, "/ingest/url", {
      method: "POST",
      body: JSON.stringify({ url }),
    });
    return apiFetch<Document>(baseUrl, `/documents/${r.id}`);
  },

  async ingestNote(title: string, content: string): Promise<Document> {
    const r = await apiFetch<{ id: string; status: string }>(baseUrl, "/ingest/note", {
      method: "POST",
      body: JSON.stringify({ text: content, title }),
    });
    return apiFetch<Document>(baseUrl, `/documents/${r.id}`);
  },

  async ingestFile(file: File): Promise<Document> {
    const form = new FormData();
    form.append("file", file);
    const r = await apiFetch<{ id: string; status: string }>(baseUrl, "/ingest/file", {
      method: "POST",
      body: form,
    });
    return apiFetch<Document>(baseUrl, `/documents/${r.id}`);
  },

  async archiveInboxItem(id: string): Promise<void> {
    await apiFetch<unknown>(baseUrl, `/inbox/${id}/archive`, { method: "POST" });
  },

  async unarchiveInboxItem(id: string): Promise<void> {
    await apiFetch<unknown>(baseUrl, `/inbox/${id}/unarchive`, { method: "POST" });
  },

  async archiveInboxItems(ids: string[]): Promise<string[]> {
    const response = await apiFetch<{ affected_document_ids: string[] }>(baseUrl, "/inbox/archive", {
      method: "POST",
      body: JSON.stringify({ document_ids: ids }),
    });
    return response.affected_document_ids;
  },

  async unarchiveInboxItems(ids: string[]): Promise<string[]> {
    const response = await apiFetch<{ affected_document_ids: string[] }>(
      baseUrl,
      "/inbox/unarchive",
      {
        method: "POST",
        body: JSON.stringify({ document_ids: ids }),
      },
    );
    return response.affected_document_ids;
  },

  async snoozeInboxItem(id: string, until: string, expectedUntil: string | null): Promise<string> {
    const response = await apiFetch<{ snoozed_until: string }>(baseUrl, `/inbox/${id}/snooze`, {
      method: "POST",
      body: JSON.stringify({ snoozed_until: until, expected_snoozed_until: expectedUntil }),
    });
    return response.snoozed_until;
  },

  async cancelInboxSnooze(id: string, expectedUntil: string): Promise<void> {
    await apiFetch<unknown>(baseUrl, `/inbox/${id}/snooze`, {
      method: "DELETE",
      body: JSON.stringify({ expected_snoozed_until: expectedUntil }),
    });
  },

  listQuarantine(stream?: string, cursor?: string): Promise<QuarantineResponse> {
    return apiFetch<QuarantineResponse>(baseUrl, `/quarantine${qs({ stream, cursor })}`);
  },

  getQuarantineItem(ledgerId: number): Promise<QuarantineItem> {
    return apiFetch<QuarantineItem>(baseUrl, `/quarantine/${ledgerId}`);
  },

  async admitQuarantined(ledgerId: number): Promise<void> {
    await apiFetch<unknown>(baseUrl, `/quarantine/${ledgerId}/admit`, { method: "POST" });
  },

  async rejectQuarantined(ledgerId: number, reason: string): Promise<void> {
    await apiFetch<unknown>(baseUrl, `/quarantine/${ledgerId}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  },

  async unrejectQuarantined(ledgerId: number): Promise<void> {
    await apiFetch<unknown>(baseUrl, `/quarantine/${ledgerId}/unreject`, { method: "POST" });
  },

  getActivity(filters: ActivityFilters = {}, signal?: AbortSignal): Promise<ActivityResponse> {
    const deadline = AbortSignal.timeout(5_000);
    return apiFetch<ActivityResponse>(baseUrl, `/activity${qs({ ...filters })}`, {
      signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
    });
  },

  getConnections(state = "open", cursor?: string): Promise<ConnectionPage> {
    return apiFetch(baseUrl, `/associations${qs({ state, cursor })}`);
  },
  getDocumentConnections(id: string, cursor?: string): Promise<ConnectionPage> {
    return apiFetch(baseUrl, `/documents/${id}/associations${qs({ cursor })}`);
  },
  refreshConnections(id: string): Promise<{ queued: boolean }> {
    return apiFetch(baseUrl, `/documents/${id}/associations/refresh`, { method: "POST" });
  },
  reviewConnection(id: string, request: ConnectionReview): Promise<DocumentConnection> {
    return apiFetch(baseUrl, `/associations/${id}/review`, { method: "POST", body: JSON.stringify(request) });
  },

  getProcessingQueue(): Promise<Document[]> {
    return apiFetch<Document[]>(baseUrl, "/processing-queue");
  },
  };
}
