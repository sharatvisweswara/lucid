import type { DataClient } from "../client";
import type {
  AnswerResponse,
  AppSettings,
  Capabilities,
  Document,
  DocumentLink,
  EntityDetail,
  EntityResult,
  InboxResponse,
  InboxSegment,
  LibraryFilters,
  LibraryResponse,
  SearchResult,
  Stream,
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

  inbox(segment: InboxSegment, _stream?: string, cursor?: string): Promise<InboxResponse> {
    let segParam: string | undefined;
    let streamParam: string | undefined;

    if (segment === "quarantine") {
      segParam = "quarantine";
    } else if (segment.startsWith("stream:")) {
      streamParam = segment.slice("stream:".length);
    } else {
      segParam = "all";
    }

    return apiFetch<InboxResponse>(
      `/inbox${qs({ segment: segParam, stream: streamParam, cursor })}`,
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

  search(query: string, limit?: number, sourceType?: string): Promise<SearchResult[]> {
    return apiFetch<SearchResult[]>("/search", {
      method: "POST",
      body: JSON.stringify({ query, limit, source_type: sourceType }),
    });
  },

  answer(question: string, sourceType?: string): Promise<AnswerResponse> {
    return apiFetch<AnswerResponse>("/answer", {
      method: "POST",
      body: JSON.stringify({ question, source_type: sourceType }),
    });
  },

  getEntities(query?: string, type?: string, limit?: number): Promise<EntityResult[]> {
    return apiFetch<EntityResult[]>(`/entities${qs({ query, type, limit })}`);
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
  }): Promise<Stream> {
    return apiFetch<Stream>("/streams", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  updateStream(
    id: string,
    data: { enabled?: boolean; poll_interval_seconds?: number },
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

  // eslint-disable-next-line @typescript-eslint/no-unused-vars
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

  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  archiveInboxItem(_id: string): Promise<void> {
    throw {
      code: "unsupported",
      message: "archiveInboxItem is not implemented (handled_state capability is disabled)",
    } satisfies ApiError;
  },

  async admitInboxItem(id: string): Promise<void> {
    await apiFetch<unknown>(`/inbox/${id}/admit`, { method: "POST" });
  },

  async rejectInboxItem(id: string, reason: string): Promise<void> {
    await apiFetch<unknown>(`/inbox/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  },

  getSettings(): Promise<AppSettings> {
    throw {
      code: "unsupported",
      message: "getSettings: no settings endpoint exists in the current API",
    } satisfies ApiError;
  },

  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  updateSettings(_data: Partial<AppSettings>): Promise<AppSettings> {
    throw {
      code: "unsupported",
      message: "updateSettings: no settings endpoint exists in the current API",
    } satisfies ApiError;
  },

  async getProcessingQueue(): Promise<Document[]> {
    const [processing, failed] = await Promise.all([
      apiFetch<LibraryResponse>("/library?status=processing"),
      apiFetch<LibraryResponse>("/library?status=failed"),
    ]);
    return [...processing.items, ...failed.items];
  },
};
