import type { DataClient } from "../client";
import type {
  AnswerResponse,
  AppSettings,
  Capabilities,
  ConnectedEntity,
  Document,
  DocumentLink,
  DocumentStatus,
  EntityDetail,
  EntityResult,
  InboxItem,
  InboxResponse,
  InboxSegment,
  LibraryFilters,
  LibraryResponse,
  SearchResult,
  Stream,
  TriageLabel,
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

// ---- raw API shapes (what the server actually returns) ----------------------

interface RawLibraryRow {
  document_id: string;
  title: string;
  status: string;
  content_type: string;
  source_kind: string;
  external_id: string | null;
  created_at: string;
  updated_at: string;
  source_meta: Record<string, unknown>;
}

interface RawDocument {
  document_id: string;
  title: string;
  status: string;
  content_type: string;
  summary: string | null;
  normalized_content: string | null;
  error_message: string | null;
  source_kind: string;
  external_id: string | null;
  created_at: string;
  updated_at: string;
  source_meta: Record<string, unknown>;
}

interface RawFeedItem {
  ledger_id: number | null;
  document_id: string | null;
  title: string;
  status: string | null;
  disposition: string | null;
  scores: Record<string, number> | null;
  labels: string[];
  external_id: string | null;
  origin: string | null;
  stream_id: string | null;
  stream_title: string | null;
  created_at: string | null;
}

interface RawStream {
  id: string;
  kind: string;
  url: string;
  title: string | null;
  enabled: boolean;
  poll_interval_seconds: number;
  last_polled_at: string | null;
  consecutive_failures: number;
  last_error: string | null;
}

interface RawConnectedEntity {
  entity_id: number;
  name: string;
  entity_type: string;
  co_occurrence_count: number;
}

interface RawSearchResult {
  document_id: string;
  title: string;
  score: number;
  best_chunk: string;
  summary: string;
  source_meta: Record<string, unknown>;
}

interface RawIngestResult {
  document_id: string;
  status: string;
}

// ---- transforms -------------------------------------------------------------

function libraryRowToDoc(row: RawLibraryRow): Document {
  return {
    id: row.document_id,
    title: row.title,
    status: row.status as DocumentStatus,
    content_type: row.content_type,
    normalized_content: null,
    summary: null,
    source_name: row.source_kind,
    source_meta: row.source_meta,
    stream_id: null,
    stream_kind: null,
    external_id: row.external_id ?? null,
    error_message: null,
    created_at: row.created_at,
    updated_at: row.updated_at,
  };
}

function rawDocToDoc(d: RawDocument): Document {
  return {
    id: d.document_id,
    title: d.title,
    status: d.status as DocumentStatus,
    content_type: d.content_type,
    normalized_content: d.normalized_content ?? null,
    summary: d.summary ? { content: d.summary } : null,
    source_name: d.source_kind,
    source_meta: d.source_meta,
    stream_id: null,
    stream_kind: null,
    external_id: d.external_id ?? null,
    error_message: d.error_message ?? null,
    created_at: d.created_at,
    updated_at: d.updated_at,
  };
}

function rawStreamToStream(s: RawStream): Stream {
  return {
    id: s.id,
    kind: s.kind,
    url: s.url,
    title: s.title,
    enabled: s.enabled,
    poll_interval_seconds: s.poll_interval_seconds,
    last_polled_at: s.last_polled_at,
    last_success_at: null,
    consecutive_failures: s.consecutive_failures,
    last_error: s.last_error,
    created_at: "",
  };
}

function rawFeedItemToInboxItem(item: RawFeedItem): InboxItem {
  // For quarantined items document_id is null; use ledger_id string as doc.id
  // so admit/reject handlers receive it and can call /inbox/{ledger_id}/admit|reject.
  const docId = item.document_id ?? String(item.ledger_id ?? "");
  const dispMap: Record<string, InboxItem["disposition"]> = {
    pending: "pending",
    quarantined: "pending",
    admitted: "admitted",
    rejected: "rejected",
  };
  return {
    document: {
      id: docId,
      title: item.title,
      status: (item.status ?? "pending") as DocumentStatus,
      content_type: "",
      normalized_content: null,
      summary: null,
      source_name: item.origin ?? "",
      source_meta: {},
      stream_id: item.stream_id ?? null,
      stream_kind: null,
      external_id: item.external_id ?? null,
      error_message: null,
      created_at: item.created_at ?? "",
      updated_at: item.created_at ?? "",
    },
    handled_state: "unread",
    triage_labels: (item.labels ?? []) as TriageLabel[],
    snippet: "",
    classifier_score:
      item.scores ? Math.max(...Object.values(item.scores)) : undefined,
    disposition: item.disposition ? dispMap[item.disposition] : undefined,
  };
}

function rawConnectedToConnected(e: RawConnectedEntity): ConnectedEntity {
  return {
    entity_id: e.entity_id,
    name: e.name,
    entity_type: e.entity_type,
    shared_document_count: e.co_occurrence_count,
  };
}

function rawSearchToSearch(r: RawSearchResult): SearchResult {
  return {
    document_id: r.document_id,
    title: r.title,
    score: r.score,
    best_chunk: r.best_chunk,
    summary: r.summary,
    source_name: "",
    source_meta: r.source_meta,
  };
}

// ---- HTTP client implementation ---------------------------------------------

export const httpDataClient: DataClient = {
  capabilities(): Promise<Capabilities> {
    return apiFetch<Capabilities>("/capabilities");
  },

  async inbox(segment: InboxSegment, _stream?: string, cursor?: string): Promise<InboxResponse> {
    let segParam: string | undefined;
    let streamParam: string | undefined;

    if (segment === "quarantine") {
      segParam = "quarantine";
    } else if (segment.startsWith("stream:")) {
      streamParam = segment.slice("stream:".length);
    } else {
      segParam = "all";
    }

    const items = await apiFetch<RawFeedItem[]>(
      `/inbox${qs({ segment: segParam, stream: streamParam, cursor })}`,
    );
    return { items: items.map(rawFeedItemToInboxItem), cursor: null };
  },

  async library(filters: LibraryFilters, cursor?: string): Promise<LibraryResponse> {
    const rows = await apiFetch<RawLibraryRow[]>(
      `/library${qs({
        source_type: filters.source_type,
        status: filters.status,
        entity: filters.entity,
        from: filters.from,
        to: filters.to,
        cursor,
      })}`,
    );
    return { items: rows.map(libraryRowToDoc), cursor: null };
  },

  async getDocument(id: string): Promise<Document> {
    const d = await apiFetch<RawDocument>(`/documents/${id}`);
    return rawDocToDoc(d);
  },

  getDocumentEntities(id: string): Promise<EntityResult[]> {
    return apiFetch<EntityResult[]>(`/documents/${id}/entities`);
  },

  getDocumentLinks(id: string): Promise<DocumentLink[]> {
    return apiFetch<DocumentLink[]>(`/documents/${id}/links`);
  },

  async reprocessDocument(id: string): Promise<Document> {
    const d = await apiFetch<RawDocument>(`/documents/${id}/reprocess`, { method: "POST" });
    return rawDocToDoc(d);
  },

  async deleteDocument(id: string): Promise<void> {
    await apiFetch<unknown>(`/documents/${id}`, { method: "DELETE" });
  },

  async search(query: string, limit?: number, sourceType?: string): Promise<SearchResult[]> {
    const results = await apiFetch<RawSearchResult[]>("/search", {
      method: "POST",
      body: JSON.stringify({ query, limit, source_type: sourceType }),
    });
    return results.map(rawSearchToSearch);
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

  async getEntity(id: number): Promise<EntityDetail> {
    const d = await apiFetch<{
      entity: EntityResult;
      documents: EntityDetail["documents"];
      connected_entities: RawConnectedEntity[];
    }>(`/entities/${id}`);
    return {
      entity: d.entity,
      documents: d.documents,
      connected_entities: d.connected_entities.map(rawConnectedToConnected),
    };
  },

  async getStreams(): Promise<Stream[]> {
    const streams = await apiFetch<RawStream[]>("/streams");
    return streams.map(rawStreamToStream);
  },

  async addStream(data: {
    kind: string;
    url: string;
    title?: string;
    config?: Record<string, unknown>;
  }): Promise<Stream> {
    const s = await apiFetch<RawStream>("/streams", {
      method: "POST",
      body: JSON.stringify(data),
    });
    return rawStreamToStream(s);
  },

  async updateStream(
    id: string,
    data: { enabled?: boolean; poll_interval_seconds?: number },
  ): Promise<Stream> {
    const s = await apiFetch<RawStream>(`/streams/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
    return rawStreamToStream(s);
  },

  async deleteStream(id: string): Promise<void> {
    await apiFetch<unknown>(`/streams/${id}`, { method: "DELETE" });
  },

  async pollStream(id: string): Promise<Stream> {
    const s = await apiFetch<RawStream>(`/streams/${id}/poll`, { method: "POST" });
    return rawStreamToStream(s);
  },

  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  async ingestUrl(url: string, _title?: string): Promise<Document> {
    const r = await apiFetch<RawIngestResult>("/ingest/url", {
      method: "POST",
      body: JSON.stringify({ url }),
    });
    const d = await apiFetch<RawDocument>(`/documents/${r.document_id}`);
    return rawDocToDoc(d);
  },

  async ingestNote(title: string, content: string): Promise<Document> {
    const r = await apiFetch<RawIngestResult>("/ingest/note", {
      method: "POST",
      body: JSON.stringify({ text: content, title }),
    });
    const d = await apiFetch<RawDocument>(`/documents/${r.document_id}`);
    return rawDocToDoc(d);
  },

  async ingestFile(file: File): Promise<Document> {
    const form = new FormData();
    form.append("file", file);
    const r = await apiFetch<RawIngestResult>("/ingest/file", { method: "POST", body: form });
    const d = await apiFetch<RawDocument>(`/documents/${r.document_id}`);
    return rawDocToDoc(d);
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
      apiFetch<RawLibraryRow[]>("/library?status=processing"),
      apiFetch<RawLibraryRow[]>("/library?status=failed"),
    ]);
    return [...processing, ...failed].map(libraryRowToDoc);
  },
};
