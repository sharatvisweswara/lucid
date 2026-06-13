import type { DataClient } from "../client";
import type {
  Capabilities,
  ChatConversation,
  ChatStreamEvent,
  ChatMessage,
  ChatResponse,
  Document,
  DocumentLink,
  EntityDetail,
  EntityResult,
  EntityTypeGroup,
  InboxResponse,
  InboxSegment,
  IntelligenceMode,
  IntelligenceSession,
  LibraryFilters,
  LibraryResponse,
  QuarantineItem,
  QuarantineResponse,
  RecentIntelligenceItem,
  SendChatMessageResponse,
  Stream,
  StreamMode,
} from "../types";

const BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api";

interface ApiError {
  code: string;
  message: string;
}

function buildApiError(code: string, message: string): ApiError {
  return { code, message };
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

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      headers:
        options.body instanceof FormData
          ? {}
          : { "Content-Type": "application/json", ...options.headers },
      ...options,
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

export const httpDataClient: DataClient = {
  capabilities(): Promise<Capabilities> {
    return apiFetch<Capabilities>("/capabilities");
  },

  inbox(segment: InboxSegment, _stream?: string, cursor?: string, label?: string): Promise<InboxResponse> {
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
      `/inbox${qs({ segment: segParam, stream: streamParam, cursor, label })}`,
    );
  },

  library(filters: LibraryFilters, cursor?: string): Promise<LibraryResponse> {
    return apiFetch<LibraryResponse>(
      `/library${qs({
        source_type: filters.source_type,
        status: filters.status,
        entity: filters.entity,
        from: filters.from,
        to: filters.to,
        stream_id: filters.stream_id,
        stream_kind: filters.stream_kind,
        origin: filters.origin,
        cursor,
      })}`,
    );
  },

  getDocument(id: string): Promise<Document> {
    return apiFetch<Document>(`/documents/${id}`);
  },

  getDocumentEntities(id: string): Promise<EntityResult[]> {
    return apiFetch<EntityResult[]>(`/documents/${id}/entities`);
  },

  getDocumentLinks(id: string): Promise<DocumentLink[]> {
    return apiFetch<DocumentLink[]>(`/documents/${id}/links`);
  },

  reprocessDocument(id: string): Promise<Document> {
    return apiFetch<Document>(`/documents/${id}/reprocess`, { method: "POST" });
  },

  async deleteDocument(id: string): Promise<void> {
    await apiFetch<unknown>(`/documents/${id}`, { method: "DELETE" });
  },

  createSession(mode: IntelligenceMode, query: string): Promise<IntelligenceSession> {
    return apiFetch<IntelligenceSession>("/intelligence/sessions", {
      method: "POST",
      body: JSON.stringify({ mode, query }),
    });
  },

  getSession(id: string): Promise<IntelligenceSession> {
    return apiFetch<IntelligenceSession>(`/intelligence/sessions/${id}`);
  },

  redoSession(id: string): Promise<IntelligenceSession> {
    return apiFetch<IntelligenceSession>(`/intelligence/sessions/${id}/redo`, {
      method: "POST",
    });
  },

  chat(messages: ChatMessage[], sourceType?: string): Promise<ChatResponse> {
    return apiFetch<ChatResponse>("/intelligence/chat", {
      method: "POST",
      body: JSON.stringify({ messages, source_type: sourceType }),
    });
  },

  createChatConversation(message: string): Promise<ChatConversation> {
    return apiFetch<ChatConversation>("/intelligence/chat/conversations", {
      method: "POST",
      body: JSON.stringify({ message }),
    });
  },

  getChatConversation(id: string): Promise<ChatConversation> {
    return apiFetch<ChatConversation>(`/intelligence/chat/conversations/${id}`);
  },

  async streamChatMessage(conversationId, message, onEvent) {
    const path = conversationId
      ? `/intelligence/chat/conversations/${conversationId}/messages/stream`
      : "/intelligence/chat/conversations/stream";

    let response: Response;
    try {
      response = await fetch(`${BASE_URL}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message }),
      });
    } catch (err) {
      throw buildApiError("network_error", String(err));
    }

    if (!response.ok) {
      throw await parseApiError(response, path);
    }

    await readChatEventStream(response, onEvent);
  },

  sendChatMessage(conversationId: string, message: string): Promise<SendChatMessageResponse> {
    return apiFetch<SendChatMessageResponse>(
      `/intelligence/chat/conversations/${conversationId}/messages`,
      {
        method: "POST",
        body: JSON.stringify({ message }),
      },
    );
  },

  retryChatMessage(conversationId: string, messageId: string): Promise<SendChatMessageResponse> {
    return apiFetch<SendChatMessageResponse>(
      `/intelligence/chat/conversations/${conversationId}/messages/${messageId}/retry`,
      { method: "POST" },
    );
  },

  getRecentIntelligence(): Promise<RecentIntelligenceItem[]> {
    return apiFetch<RecentIntelligenceItem[]>("/intelligence/recent");
  },

  getEntities(query?: string, type?: string): Promise<EntityTypeGroup[]> {
    return apiFetch<EntityTypeGroup[]>(`/entities${qs({ query, type })}`);
  },

  getEntity(id: number): Promise<EntityDetail> {
    return apiFetch<EntityDetail>(`/entities/${id}`);
  },

  getStreams(): Promise<Stream[]> {
    return apiFetch<Stream[]>("/streams");
  },

  addStream(data: {
    kind: string;
    url: string;
    title?: string;
    config?: Record<string, unknown>;
    mode?: StreamMode;
  }): Promise<Stream> {
    return apiFetch<Stream>("/streams", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  addEmailStream(data) {
    return apiFetch<Stream>("/streams/email", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  addGithubStream(data) {
    return apiFetch<Stream>("/streams/github", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  addJiraStream(data) {
    return apiFetch<Stream>("/streams/jira", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  updateStream(
    id: string,
    data: { enabled?: boolean; poll_interval_seconds?: number; mode?: StreamMode },
  ): Promise<Stream> {
    return apiFetch<Stream>(`/streams/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  async deleteStream(id: string): Promise<void> {
    await apiFetch<unknown>(`/streams/${id}`, { method: "DELETE" });
  },

  pollStream(id: string): Promise<Stream> {
    return apiFetch<Stream>(`/streams/${id}/poll`, { method: "POST" });
  },

  async ingestUrl(url: string, _title?: string): Promise<Document> {
    const r = await apiFetch<{ id: string; status: string }>("/ingest/url", {
      method: "POST",
      body: JSON.stringify({ url }),
    });
    return apiFetch<Document>(`/documents/${r.id}`);
  },

  async ingestNote(title: string, content: string): Promise<Document> {
    const r = await apiFetch<{ id: string; status: string }>("/ingest/note", {
      method: "POST",
      body: JSON.stringify({ text: content, title }),
    });
    return apiFetch<Document>(`/documents/${r.id}`);
  },

  async ingestFile(file: File): Promise<Document> {
    const form = new FormData();
    form.append("file", file);
    const r = await apiFetch<{ id: string; status: string }>("/ingest/file", {
      method: "POST",
      body: form,
    });
    return apiFetch<Document>(`/documents/${r.id}`);
  },

  async archiveInboxItem(id: string): Promise<void> {
    await apiFetch<unknown>(`/inbox/${id}/archive`, { method: "POST" });
  },

  async unarchiveInboxItem(id: string): Promise<void> {
    await apiFetch<unknown>(`/inbox/${id}/unarchive`, { method: "POST" });
  },

  listQuarantine(stream?: string, cursor?: string): Promise<QuarantineResponse> {
    return apiFetch<QuarantineResponse>(`/quarantine${qs({ stream, cursor })}`);
  },

  getQuarantineItem(ledgerId: number): Promise<QuarantineItem> {
    return apiFetch<QuarantineItem>(`/quarantine/${ledgerId}`);
  },

  async admitQuarantined(ledgerId: number): Promise<void> {
    await apiFetch<unknown>(`/quarantine/${ledgerId}/admit`, { method: "POST" });
  },

  async rejectQuarantined(ledgerId: number, reason: string): Promise<void> {
    await apiFetch<unknown>(`/quarantine/${ledgerId}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  },

  getProcessingQueue(): Promise<Document[]> {
    return apiFetch<Document[]>("/processing-queue");
  },
};
