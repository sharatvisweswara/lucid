import type { DataClient } from "../client";
import type {
  Bootstrap,
  Capabilities,
  ChatConversation,
  ChatStreamEvent,
  ChatMessage,
  ChatResponse,
  Document,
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
}

function buildApiError(code: string, message: string): ApiError {
  const error = new Error(message) as Error & ApiError;
  error.code = code;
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
    );
  }
  const errBody = body as { error?: { code?: string; message?: string } };
  const apiErr = errBody?.error;
  return buildApiError(
    apiErr?.code ?? String(response.status),
    apiErr?.message ?? response.statusText,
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

function emitSynchronousChatResult(
  conversation: ChatConversation,
  userMessage: ChatMessage,
  assistantMessage: ChatMessage,
  onEvent: (event: ChatStreamEvent) => void,
): void {
  onEvent({ event: "message_started", data: { conversation, user_message: userMessage } });
  onEvent({ event: "phase", data: { phase: "finalizing" } });
  onEvent({
    event: assistantMessage.status === "failed" ? "message_failed" : "message_completed",
    data: { conversation, user_message: userMessage, assistant_message: assistantMessage },
  });
}

function parseChatStreamFrame(frame: string): ChatStreamEvent | null {
  let eventName: string | null = null;
  const dataLines: string[] = [];

  for (const rawLine of frame.split(/\r?\n/)) {
    if (rawLine.startsWith("event:")) {
      eventName = rawLine.slice("event:".length).trim();
    } else if (rawLine.startsWith("data:")) {
      dataLines.push(rawLine.slice("data:".length).trimStart());
    }
  }

  if (!eventName || dataLines.length === 0) return null;
  return {
    event: eventName,
    data: JSON.parse(dataLines.join("\n")),
  } as ChatStreamEvent;
}

export async function readChatEventStream(
  response: Response,
  onEvent: (event: ChatStreamEvent) => void,
): Promise<void> {
  if (!response.body) {
    throw buildApiError("stream_error", "Streaming response body is unavailable.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const parsed = parseChatStreamFrame(frame);
      if (parsed) onEvent(parsed);
      boundary = buffer.indexOf("\n\n");
    }

    if (done) break;
  }

  const trailing = parseChatStreamFrame(buffer.trim());
  if (trailing) onEvent(trailing);
}

export function createHttpDataClient(backendOrigin: string): DataClient {
  const baseUrl = `${backendOrigin.replace(/\/$/, "")}/api`;

  return {
    bootstrap(): Promise<Bootstrap> {
      return apiFetch<Bootstrap>(baseUrl, "/bootstrap");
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

      if (segment === "archived") {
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
    ): Promise<void> {
      const path = conversationId
        ? `/intelligence/chat/conversations/${conversationId}/messages/stream`
        : "/intelligence/chat/conversations/stream";

      let response: Response;
      try {
        response = await fetch(`${baseUrl}${path}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message }),
        });
      } catch (err) {
        throw buildApiError("network_error", String(err));
      }

      if (!response.ok) {
        // A route-level SSE rejection happens before message_started, so no
        // turn can have been persisted. The established synchronous endpoints
        // are safe fallbacks here. Never retry after a started stream: that
        // would risk creating a duplicate user/assistant pair.
        if (conversationId) {
          const result = await apiFetch<SendChatMessageResponse>(
            baseUrl,
            `/intelligence/chat/conversations/${conversationId}/messages`,
            { method: "POST", body: JSON.stringify({ message }) },
          );
          emitSynchronousChatResult(
            result.conversation,
            result.user_message,
            result.assistant_message,
            onEvent,
          );
          return;
        }
        const conversation = await apiFetch<ChatConversation>(
          baseUrl,
          "/intelligence/chat/conversations",
          { method: "POST", body: JSON.stringify({ message }) },
        );
        const [userMessage, assistantMessage] = conversation.messages.slice(-2);
        if (!userMessage || !assistantMessage) {
          throw await parseApiError(response, path);
        }
        emitSynchronousChatResult(conversation, userMessage, assistantMessage, onEvent);
        return;
      }

      await readChatEventStream(response, onEvent);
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

  getProcessingQueue(): Promise<Document[]> {
    return apiFetch<Document[]>(baseUrl, "/processing-queue");
  },
  };
}
