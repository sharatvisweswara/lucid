import type { DataClient } from "../client";
import type {
  Capabilities,
  ChatConversation,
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
    throw { code: "network_error", message: String(err) } satisfies ApiError;
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw {
      code: "parse_error",
      message: `Non-JSON response from ${path} (status ${response.status})`,
    } satisfies ApiError;
  }

  if (!response.ok) {
    const errBody = body as { error?: { code?: string; message?: string } };
    const apiErr = errBody?.error;
    throw {
      code: apiErr?.code ?? String(response.status),
      message: apiErr?.message ?? response.statusText,
    } satisfies ApiError;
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
