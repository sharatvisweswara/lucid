import type { DataClient } from "../client";
import type {
  Bootstrap,
  Capabilities,
  ChatConversation,
  ChatMessage,
  ChatStreamEvent,
  ChatTurn,
  ChatTurnSubmission,
  Document,
  EmailCaptureConfig,
  EmailCaptureStatus,
  EmailCaptureUpdate,
  EntityAlias,
  EntityCurationEvent,
  EntityCurationResponse,
  EntityDetail,
  EntityResult,
  EntityTypeGroup,
  InboxItem,
  InboxResponse,
  InboxSegment,
  IntelligenceMode,
  IntelligenceSession,
  LibraryFilters,
  QueryScope,
  LibraryResponse,
  QuarantineItem,
  QuarantineResponse,
  SearchResponse,
  SendChatMessageResponse,
  StreamMode,
} from "../types";
import { mockDelay } from "./config";
import {
  answerFixtures,
  chatCitations,
  documentEntities,
  documentLinks,
  documents,
  entityDetails,
  entities,
  inboxMeta,
  intelligenceSessions,
  libraryDocumentIds,
  quarantineItems,
  searchResults,
  snippetFor,
  streamDocumentIds,
  streams,
} from "./fixtures";

function clone<T>(value: T): T {
  return structuredClone(value);
}

function captureStatus(
  strategy: EmailCaptureConfig["strategy"],
  previous?: Pick<EmailCaptureStatus, "skipped_count" | "pending_count" | "oldest_skipped_checked_at" | "most_recent_signal_matched_at">,
): EmailCaptureStatus {
  return {
    strategy,
    label: strategy === "all" ? "Capture all mail" : "Starred / Flagged",
    skipped_count: previous?.skipped_count ?? 0,
    pending_count: previous?.pending_count ?? 0,
    oldest_skipped_checked_at: previous?.oldest_skipped_checked_at ?? null,
    most_recent_signal_matched_at: previous?.most_recent_signal_matched_at ?? null,
  };
}

// In-memory intelligence session store. The mock has no worker, so a created
// session resolves to "ready" immediately with a canned result.
let mockSessions: IntelligenceSession[] = clone(intelligenceSessions);
let mockConversations: ChatConversation[] = [];
const mockTurns = new Map<
  string,
  { turn: ChatTurn; events: ChatStreamEvent[]; userMessageId: string; assistantMessageId: string }
>();

function mockTurnSubmission(turnId: string): ChatTurnSubmission {
  const stored = mockTurns.get(turnId);
  if (!stored) throw { code: "NOT_FOUND", message: `Turn ${turnId} not found` };
  const conversation = mockConversations.find((item) => item.id === stored.turn.conversation_id);
  if (!conversation) {
    throw { code: "NOT_FOUND", message: `Conversation ${stored.turn.conversation_id} not found` };
  }
  const userMessage = conversation.messages.find((item) => item.id === stored.userMessageId)!;
  const assistantMessage = conversation.messages.find((item) => item.id === stored.assistantMessageId)!;
  return {
    turn: clone(stored.turn),
    conversation: clone(conversation),
    user_message: clone(userMessage),
    assistant_message: clone(assistantMessage),
  };
}

function firstSentence(text: string): string {
  const i = text.indexOf(". ");
  return i > 0 ? text.slice(0, i + 1) : text.slice(0, 120);
}

function buildSessionResult(
  mode: IntelligenceMode,
  query: string,
): { result: IntelligenceSession["result"]; preview: string } {
  if (mode === "ask") {
    const fixture = answerFixtures.default!;
    return {
      result: { answer: fixture.answer, citations: clone(fixture.citations) },
      preview: firstSentence(fixture.answer),
    };
  }
  const q = query.toLowerCase();
  const results = searchResults.filter(
    (r) =>
      r.title.toLowerCase().includes(q) || r.best_chunk.toLowerCase().includes(q) || q.length < 3,
  );
  return {
    result: {
      results: clone(results),
      total_count: results.length,
      limit: results.length || 10,
      offset: 0,
      search_latency_ms: 142,
    },
    preview: `${results.length} result${results.length === 1 ? "" : "s"} found`,
  };
}

class MockStore {
  documents = clone(documents);
  inboxMeta = clone(inboxMeta);
  streams = clone(streams);
  quarantine = clone(quarantineItems);
  // Items rejected via the UI, kept so unreject (Undo) can restore them. Mirrors
  // the real backend, where reject moves the row to the rejected disposition
  // (out of the quarantine queue) and unreject moves it back to quarantined.
  rejected: QuarantineItem[] = [];
}

const store = new MockStore();

function entityNameKey(name: string): string {
  // JavaScript has no casefold primitive. These replacements cover the
  // multi-character/special lowercase differences relevant to NFKC spelling
  // keys while keeping the result locale-independent like Python casefold().
  return name
    .normalize("NFKC")
    .trim()
    .replace(/\s+/gu, " ")
    .toLowerCase()
    .replace(/ß/gu, "ss")
    .replace(/ς/gu, "σ")
    .replace(/ſ/gu, "s");
}

function mockError(code: string, message: string): never {
  const error = new Error(message) as Error & { code: string };
  error.code = code;
  throw error;
}

function inboxItemsForSegment(segment: InboxSegment): InboxItem[] {
  releaseDueMockSnoozes();
  const streamIds = streamDocumentIds();
  // Only inbox-mode stream documents appear in the inbox
  const inboxStreamIds = new Set(
    store.streams.filter((s) => s.mode === "inbox").map((s) => s.id),
  );
  let ids = streamIds.filter((id) => inboxStreamIds.has(store.documents[id]?.stream_id ?? ""));

  if (segment === "archived") {
    ids = ids.filter((id) => (store.inboxMeta[id]?.archived_at ?? null) !== null);
  } else if (segment === "snoozed") {
    ids = ids.filter(
      (id) =>
        (store.inboxMeta[id]?.archived_at ?? null) === null &&
        (store.inboxMeta[id]?.snoozed_until ?? null) !== null,
    );
  } else if (segment.startsWith("stream:")) {
    const streamId = segment.slice("stream:".length);
    ids = ids.filter(
      (id) =>
        store.documents[id]?.stream_id === streamId &&
        (store.inboxMeta[id]?.archived_at ?? null) === null &&
        (store.inboxMeta[id]?.snoozed_until ?? null) === null,
    );
  } else {
    ids = ids.filter(
      (id) =>
        (store.inboxMeta[id]?.archived_at ?? null) === null &&
        (store.inboxMeta[id]?.snoozed_until ?? null) === null,
    );
  }

  return ids
    .map((id) => {
      const doc = store.documents[id]!;
      const meta = store.inboxMeta[id] ?? { archived_at: null, triage_labels: [] };
      return {
        document: doc,
        archived_at: meta.archived_at,
        triage_labels: meta.triage_labels,
        snippet: snippetFor(doc),
        classifier_score: meta.classifier_score,
        decided_by_rule: meta.decided_by_rule,
        disposition: meta.disposition,
        snoozed_until: meta.snoozed_until ?? null,
      } satisfies InboxItem;
    })
    .sort((a, b) => {
      if (segment === "snoozed") {
        return (a.snoozed_until ?? "").localeCompare(b.snoozed_until ?? "");
      }
      const resurfacedA = store.inboxMeta[a.document.id]?.resurfaced_at ?? "";
      const resurfacedB = store.inboxMeta[b.document.id]?.resurfaced_at ?? "";
      return (
        resurfacedB.localeCompare(resurfacedA) ||
        new Date(b.document.created_at).getTime() - new Date(a.document.created_at).getTime()
      );
    });
}

function releaseDueMockSnoozes() {
  const now = new Date().toISOString();
  for (const meta of Object.values(store.inboxMeta)) {
    if (meta.archived_at === null && meta.snoozed_until && meta.snoozed_until <= now) {
      meta.snoozed_until = null;
      meta.resurfaced_at = now;
    }
  }
}

function filterLibrary(filters: LibraryFilters): Document[] {
  let ids = libraryDocumentIds().filter((id) => store.documents[id]);

  if (filters.source_type) {
    ids = ids.filter((id) => store.documents[id]!.source_name === filters.source_type);
  }
  if (filters.status) {
    ids = ids.filter((id) => store.documents[id]!.status === filters.status);
  }
  if (filters.entity) {
    const entityId = Number(filters.entity);
    ids = ids.filter((id) =>
      (documentEntities[id] ?? []).some((e) => e.entity_id === entityId),
    );
  }
  if (filters.from) {
    const from = new Date(filters.from).getTime();
    ids = ids.filter((id) => new Date(store.documents[id]!.created_at).getTime() >= from);
  }
  if (filters.to) {
    const to = new Date(filters.to).getTime();
    ids = ids.filter((id) => new Date(store.documents[id]!.created_at).getTime() <= to);
  }
  if (filters.stream_id) {
    ids = ids.filter((id) => store.documents[id]!.stream_id === filters.stream_id);
  }
  if (filters.stream_kind) {
    ids = ids.filter((id) => store.documents[id]!.stream_kind === filters.stream_kind);
  }
  if (filters.origin === "stream") {
    ids = ids.filter((id) => store.documents[id]!.stream_id !== null);
  }
  if (filters.origin === "manual") {
    ids = ids.filter((id) => store.documents[id]!.stream_id === null);
  }

  const sort = filters.sort ?? "created_at";
  const direction = filters.order === "asc" ? 1 : -1;
  const sortValue = (document: Document): string => {
    if (sort === "source") return document.source_name;
    return sort === "created_at" ? document.created_at : document.updated_at;
  };

  return ids.map((id) => store.documents[id]!).sort((a, b) => {
    const valueComparison = sortValue(a).localeCompare(sortValue(b));
    return (valueComparison || a.id.localeCompare(b.id)) * direction;
  });
}

function transitionInboxItems(ids: string[], archived: boolean): string[] {
  const affectedIds = [...new Set(ids)];
  const inboxStreamIds = new Set(
    store.streams.filter((stream) => stream.mode === "inbox").map((stream) => stream.id),
  );
  const invalidId = affectedIds.find((id) => {
    const document = store.documents[id];
    const meta = store.inboxMeta[id];
    return (
      !document ||
      !inboxStreamIds.has(document.stream_id ?? "") ||
      (archived ? (meta?.archived_at ?? null) !== null : (meta?.archived_at ?? null) === null)
      || (archived && (meta?.snoozed_until ?? null) !== null)
    );
  });

  if (invalidId) {
    throw {
      code: "INVALID_INBOX_TRANSITION",
      message: `Document ${invalidId} cannot be ${archived ? "archived" : "unarchived"}`,
    };
  }

  const archivedAt = archived ? new Date().toISOString() : null;
  for (const id of affectedIds) {
    store.inboxMeta[id] ??= { archived_at: null, triage_labels: [] };
    store.inboxMeta[id].archived_at = archivedAt;
    if (archived) {
      store.inboxMeta[id].snoozed_until = null;
      store.inboxMeta[id].resurfaced_at = null;
    }
  }
  return affectedIds;
}

type EntityCurationMethods = Pick<
  DataClient,
  | "library"
  | "getDocumentEntities"
  | "getEntities"
  | "getEntity"
  | "addEntityAlias"
  | "removeEntityAlias"
  | "mergeEntities"
>;

/** Build isolated entity state so mutations never leak between mock consumers. */
function createEntityCurationMethods(): EntityCurationMethods {
  const entityStore = {
    documents: clone(documents),
    entities: clone(entities),
    details: clone(entityDetails),
    documentEntities: clone(documentEntities),
    aliases: [] as EntityAlias[],
    events: [] as EntityCurationEvent[],
    retiredIds: new Map<number, number>(),
    retiredEntities: new Map<number, EntityResult>(),
    mergeDocumentCounts: new Map<number, number>(),
    idempotencyKeys: new Map<string, { sourceId: number; targetId: number }>(),
    nextAliasId: 1,
    nextEventId: 1,
  };

  function canonicalEntityId(entityId: number): number {
    let canonicalId = entityId;
    const visited = new Set<number>();
    while (entityStore.retiredIds.has(canonicalId)) {
      if (visited.has(canonicalId)) {
        mockError("invalid_entity_state", `entity redirect cycle includes ${canonicalId}`);
      }
      visited.add(canonicalId);
      canonicalId = entityStore.retiredIds.get(canonicalId)!;
    }
    return canonicalId;
  }

  function activeEntity(entityId: number): EntityResult {
    const entity = entityStore.entities.find((item) => item.entity_id === entityId);
    if (!entity) mockError("entity_not_found", `entity ${entityId} not found`);
    return entity;
  }

  function detailFor(entity: EntityResult): EntityDetail {
    const existing = entityStore.details[entity.entity_id];
    const detail: EntityDetail = existing ?? {
      entity,
      documents: [],
      connected_entities: [],
      resolved_from_entity_id: null,
      aliases: [],
      curation_events: [],
    };
    detail.entity = entity;
    for (const [documentId, rows] of Object.entries(entityStore.documentEntities)) {
      const row = rows.find((item) => item.entity_id === entity.entity_id);
      const document = entityStore.documents[documentId];
      if (!row || !document || detail.documents.some((item) => item.document_id === documentId)) {
        continue;
      }
      detail.documents.push({
        document_id: documentId,
        title: document.title,
        mention_count: row.document_count,
        source_meta: clone(document.source_meta),
        url: document.url,
      });
    }
    detail.documents.sort((left, right) =>
      right.mention_count - left.mention_count || left.document_id.localeCompare(right.document_id),
    );
    entityStore.details[entity.entity_id] = detail;
    return detail;
  }

  function syncCurationDetail(entityId: number): EntityDetail {
    const entity = activeEntity(entityId);
    const detail = detailFor(entity);
    const historyEntityIds = new Set([
      entityId,
      ...Array.from(entityStore.retiredIds.entries())
        .filter(([, canonicalId]) => canonicalId === entityId)
        .map(([sourceId]) => sourceId),
    ]);
    detail.aliases = [
      ...entityStore.aliases
        .filter((alias) => alias.canonical_entity_id === entityId)
        .sort((left, right) =>
          left.name_key.localeCompare(right.name_key) || (left.alias_id ?? 0) - (right.alias_id ?? 0),
        ),
      ...Array.from(entityStore.retiredEntities.values())
        .filter((source) => entityStore.retiredIds.get(source.entity_id) === entityId)
        .sort((left, right) => left.entity_id - right.entity_id)
        .map((source) => ({
          alias_id: null,
          canonical_entity_id: entityId,
          name: source.name,
          name_key: entityNameKey(source.name),
          entity_type: source.entity_type,
          created_at: null,
          source_entity_id: source.entity_id,
        })),
    ];
    detail.curation_events = entityStore.events.filter(
      (event) =>
        (event.canonical_entity_id !== null &&
          historyEntityIds.has(event.canonical_entity_id)) ||
        (event.source_entity_id !== null && historyEntityIds.has(event.source_entity_id)),
    );
    return detail;
  }

  function eventTimestamp(sequence: number): string {
    return new Date(Date.UTC(2026, 0, 1, 0, 0, sequence)).toISOString();
  }

  function addCurationEvent(
    operation: EntityCurationEvent["operation"],
    canonicalId: number,
    sourceId: number | null = null,
    payload: Record<string, unknown> = {},
  ): void {
    const sequence = entityStore.nextEventId++;
    entityStore.events.push({
      event_id: `00000000-0000-4000-8000-${String(sequence).padStart(12, "0")}`,
      operation,
      canonical_entity_id: canonicalId,
      source_entity_id: sourceId,
      payload,
      created_at: eventTimestamp(sequence),
    });
  }

  return {
    async library(filters): Promise<LibraryResponse> {
      await mockDelay();
      if (!filters.entity) return { items: filterLibrary(filters), cursor: null };
      const canonicalId = canonicalEntityId(Number(filters.entity));
      const items = filterLibrary({ ...filters, entity: undefined }).filter((document) =>
        (entityStore.documentEntities[document.id] ?? []).some(
          (entity) => entity.entity_id === canonicalId,
        ),
      );
      return { items, cursor: null };
    },

    async getDocumentEntities(id) {
      await mockDelay();
      return clone(entityStore.documentEntities[id] ?? []);
    },

    async getEntities(query, type, limit = 50): Promise<EntityTypeGroup[]> {
      await mockDelay();
      let list = entityStore.entities;
      if (query) {
        const queryKey = entityNameKey(query);
        list = list.filter(
          (entity) =>
            entityNameKey(entity.name).includes(queryKey) ||
            entity.entity_type.toLowerCase().includes(queryKey) ||
            entityStore.aliases.some(
              (alias) =>
                alias.canonical_entity_id === entity.entity_id &&
                alias.name_key.includes(queryKey),
            ) ||
            Array.from(entityStore.retiredEntities.values()).some(
              (source) =>
                entityStore.retiredIds.get(source.entity_id) === entity.entity_id &&
                entityNameKey(source.name).includes(queryKey),
            ),
        );
      }
      if (type) list = list.filter((entity) => entity.entity_type === type.toLowerCase());
      const groups = new Map<string, EntityResult[]>();
      for (const entity of list) {
        const group = groups.get(entity.entity_type) ?? [];
        group.push(entity);
        groups.set(entity.entity_type, group);
      }
      let remaining = Math.max(limit, 0);
      return clone(
        Array.from(groups.entries())
          .sort(([left], [right]) => left.localeCompare(right))
          .flatMap(([entity_type, all]) => {
            all.sort((left, right) =>
              right.document_count - left.document_count ||
              entityNameKey(left.name).localeCompare(entityNameKey(right.name)) ||
              left.entity_id - right.entity_id,
            );
            const visible = all.slice(0, remaining);
            remaining -= visible.length;
            return visible.length
              ? [{ entity_type, entities: visible, total_count: all.length }]
              : [];
          }),
      );
    },

    async getEntity(id) {
      await mockDelay();
      const canonicalId = canonicalEntityId(id);
      const entity = entityStore.entities.find((item) => item.entity_id === canonicalId);
      if (!entity) mockError("entity_not_found", `entity ${id} not found`);
      const detail = syncCurationDetail(canonicalId);
      return clone({
        ...detail,
        resolved_from_entity_id: canonicalId === id ? null : id,
      });
    },

    async addEntityAlias(entityId, name): Promise<EntityCurationResponse> {
      await mockDelay();
      if (entityStore.retiredIds.has(entityId)) {
        mockError("entity_retired", `entity ${entityId} is retired and cannot own aliases`);
      }
      const entity = activeEntity(entityId);
      const nameKey = entityNameKey(name);
      if (!nameKey || nameKey === entityNameKey(entity.name)) {
        mockError("invalid_alias", "alias name is invalid or already canonical");
      }
      const activeOwner = entityStore.entities.find(
        (item) => item.entity_type === entity.entity_type && entityNameKey(item.name) === nameKey,
      );
      const retainedOwner = Array.from(entityStore.retiredEntities.values()).find(
        (item) => item.entity_type === entity.entity_type && entityNameKey(item.name) === nameKey,
      );
      const existing = entityStore.aliases.find(
        (item) => item.entity_type === entity.entity_type && item.name_key === nameKey,
      );
      if (
        (activeOwner && activeOwner.entity_id !== entityId) ||
        retainedOwner ||
        (existing && existing.canonical_entity_id !== entityId)
      ) {
        mockError("alias_conflict", "alias spelling belongs to another entity");
      }
      const alias = existing ?? {
        alias_id: entityStore.nextAliasId++,
        canonical_entity_id: entityId,
        name: name.trim(),
        name_key: nameKey,
        entity_type: entity.entity_type,
        created_at: eventTimestamp(entityStore.nextEventId),
        source_entity_id: null,
      };
      if (!existing) {
        entityStore.aliases.push(alias);
        addCurationEvent("alias_added", entityId, null, {
          alias_id: alias.alias_id,
          name: alias.name,
          name_key: alias.name_key,
          entity_type: alias.entity_type,
        });
      }
      syncCurationDetail(entityId);
      return {
        operation: "alias_added",
        entity: clone(entity),
        alias: clone(alias),
        source_entity_id: null,
        affected_document_count: 0,
        idempotent: false,
      };
    },

    async removeEntityAlias(entityId, aliasId): Promise<EntityCurationResponse> {
      await mockDelay();
      if (entityStore.retiredIds.has(entityId)) {
        mockError("entity_retired", `entity ${entityId} is retired and cannot own aliases`);
      }
      const entity = activeEntity(entityId);
      const aliasIndex = entityStore.aliases.findIndex(
        (item) => item.alias_id === aliasId && item.canonical_entity_id === entityId,
      );
      if (aliasIndex < 0) {
        mockError("alias_not_found", `alias ${aliasId} not found for entity ${entityId}`);
      }
      const alias = entityStore.aliases.splice(aliasIndex, 1)[0]!;
      addCurationEvent("alias_removed", entityId, null, {
        alias_id: alias.alias_id,
        name: alias.name,
        name_key: alias.name_key,
        entity_type: alias.entity_type,
      });
      syncCurationDetail(entityId);
      return {
        operation: "alias_removed",
        entity: clone(entity),
        alias: clone(alias),
        source_entity_id: null,
        affected_document_count: 0,
        idempotent: false,
      };
    },

    async mergeEntities(sourceId, targetId, idempotencyKey): Promise<EntityCurationResponse> {
      await mockDelay();
      if (sourceId === targetId) {
        mockError("invalid_merge", "an entity cannot be merged into itself");
      }
      if (idempotencyKey !== undefined) {
        const prior = entityStore.idempotencyKeys.get(idempotencyKey);
        if (prior && (prior.sourceId !== sourceId || prior.targetId !== targetId)) {
          mockError(
            "idempotency_conflict",
            "idempotency key was already used for another curation operation",
          );
        }
      }
      if (entityStore.retiredIds.has(targetId)) {
        mockError("entity_retired", `target entity ${targetId} is retired and cannot receive a merge`);
      }
      const target = activeEntity(targetId);
      const previousTarget = entityStore.retiredIds.get(sourceId);
      if (previousTarget !== undefined) {
        if (previousTarget !== targetId) {
          mockError("merge_conflict", `entity ${sourceId} already resolves to ${previousTarget}`);
        }
        return {
          operation: "merge",
          entity: clone(target),
          alias: null,
          source_entity_id: sourceId,
          affected_document_count: entityStore.mergeDocumentCounts.get(sourceId) ?? 0,
          idempotent: true,
        };
      }
      const source = activeEntity(sourceId);
      if (source.entity_type !== target.entity_type) {
        mockError("type_mismatch", "source and target entities must have the same type");
      }

      const sourceDetail = detailFor(source);
      const targetDetail = detailFor(target);
      const sourceDocuments = sourceDetail.documents;
      for (const sourceDocument of sourceDocuments) {
        const targetDocument = targetDetail.documents.find(
          (document) => document.document_id === sourceDocument.document_id,
        );
        if (targetDocument) {
          targetDocument.mention_count += sourceDocument.mention_count;
        } else {
          targetDetail.documents.push(clone(sourceDocument));
          target.document_count += 1;
        }
      }
      target.document_count = targetDetail.documents.length;
      for (const [documentId, documentEntityRows] of Object.entries(
        entityStore.documentEntities,
      )) {
        const sourceIndex = documentEntityRows.findIndex(
          (entity) => entity.entity_id === sourceId,
        );
        if (sourceIndex < 0) continue;
        const sourceRow = documentEntityRows[sourceIndex]!;
        const targetRow = documentEntityRows.find((entity) => entity.entity_id === targetId);
        if (targetRow) targetRow.document_count += sourceRow.document_count;
        else documentEntityRows.push({ ...clone(target), document_count: sourceRow.document_count });
        entityStore.documentEntities[documentId] = documentEntityRows.filter(
          (entity) => entity.entity_id !== sourceId,
        );
      }

      entityStore.entities = entityStore.entities.filter((item) => item.entity_id !== sourceId);
      for (const [retiredSourceId, canonicalId] of entityStore.retiredIds) {
        if (canonicalId === sourceId) entityStore.retiredIds.set(retiredSourceId, targetId);
      }
      entityStore.retiredIds.set(sourceId, targetId);
      entityStore.retiredEntities.set(sourceId, source);
      entityStore.mergeDocumentCounts.set(sourceId, sourceDocuments.length);
      for (const alias of entityStore.aliases) {
        if (alias.canonical_entity_id === sourceId) alias.canonical_entity_id = targetId;
      }
      if (idempotencyKey !== undefined) {
        entityStore.idempotencyKeys.set(idempotencyKey, { sourceId, targetId });
      }
      addCurationEvent("merge", targetId, sourceId, {
        affected_document_count: sourceDocuments.length,
      });
      syncCurationDetail(targetId);
      return {
        operation: "merge",
        entity: clone(target),
        alias: null,
        source_entity_id: sourceId,
        affected_document_count: sourceDocuments.length,
        idempotent: false,
      };
    },
  };
}

const baseMockDataClient: DataClient = {
  modelSettings: null,
  schedules: null,
  async bootstrap(): Promise<Bootstrap> {
    await mockDelay();
    return {
      product_name: "Lucid",
      backend_version: "0.1.0",
      api_version: "2026-06-16",
      capabilities: {
        triage: true,
        handled_state: true,
        dev_streams: false,
        graph_viz: true,
      },
      supported_stream_kinds: ["rss", "email", "github", "jira", "slack", "privacy", "plaid"],
    };
  },

  async capabilities(): Promise<Capabilities> {
    await mockDelay();
    return {
      triage: true,
      handled_state: true,
      dev_streams: false,
      graph_viz: true,
    };
  },

  async inbox(segment, _stream, _cursor, label): Promise<InboxResponse> {
    await mockDelay();
    let items = inboxItemsForSegment(segment);
    if (label) {
      items = items.filter((item) => item.triage_labels.includes(label as InboxItem["triage_labels"][number]));
    }
    return { items, cursor: null };
  },

  async getDocument(id) {
    await mockDelay();
    const doc = store.documents[id];
    if (!doc) throw { code: "NOT_FOUND", message: `Document ${id} not found` };
    return doc;
  },

  async getDocumentUnderstanding() {
    return { enabled: false, evidence_generation: null, run_id: null,
      status: "not_requested", attempt: 0, source: null, report: null };
  },

  async correctDocumentUnderstanding() {
    throw new Error("Editing analysis requires a connected backend.");
  },

  async retryDocumentUnderstanding() {
    throw new Error("Document understanding requires a connected backend.");
  },

  async getDocumentLinks(id) {
    await mockDelay();
    return clone(documentLinks[id] ?? []);
  },

  async reprocessDocument(id) {
    await mockDelay();
    const doc = store.documents[id];
    if (!doc) throw { code: "NOT_FOUND", message: `Document ${id} not found` };
    if (doc.status !== "failed") {
      throw {
        code: "NOT_FAILED",
        message: `Document ${id} is not in failed status`,
      };
    }
    doc.status = "processing";
    doc.error_message = null;
    return doc;
  },

  async deleteDocument(id) {
    await mockDelay();
    delete store.documents[id];
    delete store.inboxMeta[id];
  },

  async search(query, limit, offset = 0, _scope?: QueryScope): Promise<SearchResponse> {
    await mockDelay();
    const q = query.toLowerCase();
    const matches = searchResults.filter(
      (r) =>
        r.title.toLowerCase().includes(q) || r.best_chunk.toLowerCase().includes(q) || q.length < 3,
    );
    return {
      results: clone(matches.slice(offset, offset + limit)),
      total_count: matches.length,
      limit,
      offset,
      search_latency_ms: 142 + offset,
    };
  },

  async createSession(mode, query, scope?: QueryScope) {
    await mockDelay();
    const cleaned = query.trim();
    const existing = mockSessions.find(
      (s) =>
        s.mode === mode &&
        s.query.toLowerCase() === cleaned.toLowerCase() &&
        JSON.stringify(s.scope ?? {}) === JSON.stringify(scope ?? {}),
    );
    if (existing) {
      existing.updated_at = new Date().toISOString();
      return clone(existing);
    }
    const { result, preview } = buildSessionResult(mode, cleaned);
    const session: IntelligenceSession = {
      id: `sess-${mockSessions.length + 1}`,
      mode,
      query: cleaned,
      scope,
      preview,
      status: "ready",
      result,
      updated_at: new Date().toISOString(),
    };
    mockSessions = [session, ...mockSessions];
    return clone(session);
  },

  async getSession(id) {
    await mockDelay();
    const session = mockSessions.find((s) => s.id === id);
    if (!session) throw new Error("session not found");
    return clone(session);
  },

  async redoSession(id) {
    await mockDelay();
    const session = mockSessions.find((s) => s.id === id);
    if (!session) throw new Error("session not found");
    session.updated_at = new Date().toISOString();
    return clone(session);
  },

  async chat(messages, _sourceType) {
    await mockDelay();
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    const topic = lastUser?.content.trim() || "that";
    return {
      message: {
        id: `assistant-${messages.length}`,
        role: "assistant",
        status: "ready",
        content: `Here's what the corpus says about **${topic}**: hybrid retrieval combines dense vector search with full-text search, reranked using Reciprocal Rank Fusion [1]. The implementation sits on Postgres with pgvector [2].`,
        citations: clone(chatCitations),
      },
    };
  },

  async createChatConversation(message) {
    await mockDelay();
    const now = new Date().toISOString();
    const conversation: ChatConversation = {
      id: crypto.randomUUID(),
      title: message.slice(0, 80),
      preview: "Here's what the corpus says about your question.",
      status: "ready",
      created_at: now,
      updated_at: now,
      messages: [
        {
          id: crypto.randomUUID(),
          role: "user",
          content: message,
          status: "ready",
          created_at: now,
        },
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content:
            "Here's what the corpus says about your question: hybrid retrieval combines dense vector search with full-text search, reranked using Reciprocal Rank Fusion.",
          status: "ready",
          citations: clone(chatCitations),
          created_at: now,
        },
      ],
    };
    mockConversations = [conversation, ...mockConversations];
    return clone(conversation);
  },

  async getChatConversation(id) {
    await mockDelay();
    const conversation = mockConversations.find((item) => item.id === id);
    if (!conversation) throw { code: "NOT_FOUND", message: `Conversation ${id} not found` };
    return clone(conversation);
  },

  async streamChatMessage(conversationId, message, onEvent) {
    await mockDelay();
    const now = new Date().toISOString();
    let conversation = conversationId
      ? mockConversations.find((item) => item.id === conversationId)
      : undefined;
    if (conversationId && !conversation) {
      throw { code: "NOT_FOUND", message: `Conversation ${conversationId} not found` };
    }

    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: message,
      status: "ready",
      created_at: now,
    };
    const assistantMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "assistant",
      content: "",
      status: "pending",
      created_at: now,
    };

    if (!conversation) {
      conversation = {
        id: crypto.randomUUID(),
        title: message.slice(0, 80),
        preview: "",
        status: "processing",
        created_at: now,
        updated_at: now,
        messages: [userMessage, assistantMessage],
      };
      mockConversations = [conversation, ...mockConversations];
    } else {
      conversation.messages = [...conversation.messages, userMessage, assistantMessage];
      conversation.status = "processing";
      conversation.updated_at = now;
    }

    const turn: ChatTurn = {
      id: crypto.randomUUID(),
      conversation_id: conversation.id,
      user_message_id: userMessage.id,
      assistant_message_id: assistantMessage.id,
      status: "queued",
      attempt: 0,
      event_sequence: 0,
      phase: "queued",
      assistant_draft: "",
      error_code: null,
      error: null,
      deadline_at: new Date(Date.now() + 10 * 60_000).toISOString(),
      created_at: now,
      started_at: null,
      finished_at: null,
      updated_at: now,
    };
    userMessage.turn_id = turn.id;
    assistantMessage.turn_id = turn.id;
    conversation.active_turn = turn;
    mockTurns.set(turn.id, {
      turn,
      events: [],
      userMessageId: userMessage.id,
      assistantMessageId: assistantMessage.id,
    });
    let sequence = 0;
    const emit = (event: ChatStreamEvent) => {
      const sequenced = { ...event, sequence: ++sequence } as ChatStreamEvent;
      turn.event_sequence = sequence;
      mockTurns.get(turn.id)!.events.push(clone(sequenced));
      onEvent(sequenced);
    };

    onEvent({
      event: "message_started",
      data: {
        conversation: clone(conversation),
        user_message: clone(userMessage),
        assistant_message: clone(assistantMessage),
        turn: clone(turn),
      },
    });
    turn.status = "running";
    turn.phase = "thinking";
    turn.started_at = new Date().toISOString();
    emit({ event: "turn_running", data: { status: "running", phase: "thinking" } });
    emit({ event: "thinking_started", data: {} });
    emit({
      event: "thinking_delta",
      data: { content: "Checking the most relevant notes and summaries.\n" },
    });
    emit({
      event: "tool_call_started",
      data: {
        tool_name: "retrieve_context",
        arguments: { query: message, limit: 8 },
      },
    });
    emit({
      event: "tool_call_completed",
      data: {
        tool_name: "retrieve_context",
        arguments: { query: message, limit: 8 },
        returned_document_ids: chatCitations.map((citation) => citation.document_id),
      },
    });

    const parts = [
      "Here's what the corpus says about ",
      `**${message}**`,
      ": hybrid retrieval combines dense vector search with full-text search, reranked using Reciprocal Rank Fusion.",
    ];
    for (const content of parts) {
      emit({ event: "assistant_delta", data: { content } });
    }
    assistantMessage.content = parts.join("");
    assistantMessage.status = "ready";
    assistantMessage.citations = clone(chatCitations);
    assistantMessage.created_at = new Date().toISOString();
    conversation.preview = assistantMessage.content;
    conversation.status = "ready";
    conversation.updated_at = assistantMessage.created_at!;
    conversation.active_turn = null;
    turn.status = "succeeded";
    turn.phase = "completed";
    turn.assistant_draft = assistantMessage.content;
    turn.finished_at = assistantMessage.created_at;
    turn.updated_at = assistantMessage.created_at;

    emit({
      event: "message_completed",
      data: {
        turn: clone(turn),
        conversation: clone(conversation),
        user_message: clone(userMessage),
        assistant_message: clone(assistantMessage),
      },
    });
  },

  async getChatTurn(turnId) {
    await mockDelay();
    return clone(mockTurnSubmission(turnId).turn);
  },

  async resumeChatTurn(turnId, onEvent, afterSequence = 0, signal) {
    await mockDelay();
    if (signal?.aborted) throw signal.reason ?? new DOMException("Aborted", "AbortError");
    const stored = mockTurns.get(turnId);
    if (!stored) throw { code: "NOT_FOUND", message: `Turn ${turnId} not found` };
    stored.events
      .filter((event) => (event.sequence ?? 0) > afterSequence)
      .forEach((event) => onEvent(clone(event)));
  },

  async cancelChatTurn(turnId) {
    await mockDelay();
    const stored = mockTurns.get(turnId);
    if (!stored) throw { code: "NOT_FOUND", message: `Turn ${turnId} not found` };
    if (!["queued", "running", "cancel_requested"].includes(stored.turn.status)) {
      throw { code: "TURN_NOT_CANCELLABLE", message: "This turn has already finished." };
    }
    stored.turn.status = "cancel_requested";
    stored.turn.phase = "cancelling";
    return mockTurnSubmission(turnId);
  },

  async retryChatTurn(turnId) {
    await mockDelay();
    const stored = mockTurns.get(turnId);
    if (!['failed', 'cancelled'].includes(stored?.turn.status ?? "")) {
      throw { code: "TURN_NOT_RETRYABLE", message: "Only failed or cancelled turns can retry." };
    }
    stored!.turn.status = "queued";
    stored!.turn.phase = "queued";
    stored!.turn.error = null;
    stored!.turn.error_code = null;
    stored!.turn.finished_at = null;
    return mockTurnSubmission(turnId);
  },

  async sendChatMessage(conversationId, message) {
    await mockDelay();
    const conversation = mockConversations.find((item) => item.id === conversationId);
    if (!conversation) throw { code: "NOT_FOUND", message: `Conversation ${conversationId} not found` };
    const now = new Date().toISOString();
    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: message,
      status: "ready",
      created_at: now,
    };
    const assistantMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "assistant",
      content: `Follow-up answer for **${message}** with corpus citations.`,
      status: "ready",
      citations: clone(chatCitations),
      created_at: now,
    };
    conversation.messages = [...conversation.messages, userMessage, assistantMessage];
    conversation.preview = assistantMessage.content;
    conversation.updated_at = now;
    const result: SendChatMessageResponse = {
      user_message: userMessage,
      assistant_message: assistantMessage,
      conversation,
    };
    return clone(result);
  },

  async retryChatMessage(conversationId, messageId) {
    await mockDelay();
    const conversation = mockConversations.find((item) => item.id === conversationId);
    if (!conversation) throw { code: "NOT_FOUND", message: `Conversation ${conversationId} not found` };
    const index = conversation.messages.findIndex((item) => item.id === messageId);
    if (index === -1) throw { code: "NOT_FOUND", message: `Message ${messageId} not found` };
    const target = conversation.messages[index]!;
    target.status = "ready";
    target.error = null;
    target.content = "Retried answer with refreshed corpus evidence.";
    target.citations = clone(chatCitations);
    target.created_at = new Date().toISOString();
    conversation.preview = target.content;
    conversation.updated_at = target.created_at;
    return clone({
      user_message: conversation.messages[index - 1]!,
      assistant_message: target,
      conversation,
    });
  },

  async getRecentIntelligence() {
    await mockDelay();
    return clone(
      [
        ...mockSessions.map(({ id, mode, query, preview, status, updated_at }) => ({
          id,
          mode,
          query,
          preview,
          status,
          updated_at,
        })),
        ...mockConversations.map(({ id, title, preview, status, updated_at }) => ({
          id,
          mode: "chat" as const,
          query: title,
          preview,
          status,
          updated_at,
        })),
      ]
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
        .slice(0, 20)
    );
  },

  ...createEntityCurationMethods(),

  async getStreams() {
    await mockDelay();
    return clone(store.streams);
  },

  async addStream(data) {
    await mockDelay();
    const defaultMode: StreamMode = data.kind === "rss" ? "inbox" : "capture";
    const stream = {
      id: crypto.randomUUID(),
      kind: data.kind,
      mode: data.mode ?? defaultMode,
      url: data.url,
      title: data.title ?? data.url,
      enabled: true,
      poll_interval_seconds: 3600,
      last_polled_at: null,
      last_success_at: null,
      consecutive_failures: 0,
      last_error: null,
      created_at: new Date().toISOString(),
      config: data.config ?? null,
    };
    store.streams.push(stream);
    return stream;
  },

  async addEmailStream(data) {
    await mockDelay();
    const capture = {
      strategy: data.email_capture?.strategy ?? "starred",
      initial_backfill_count: data.email_capture?.initial_backfill_count ?? 20,
    } satisfies Required<EmailCaptureConfig>;
    const stream = {
      id: crypto.randomUUID(),
      kind: "email",
      mode: data.mode ?? "capture",
      url: `imap://${data.host}`,
      title: `${data.username} (${data.host})`,
      enabled: true,
      poll_interval_seconds: 3600,
      last_polled_at: null,
      last_success_at: null,
      consecutive_failures: 0,
      last_error: null,
      created_at: new Date().toISOString(),
      config: {
        host: data.host,
        port: data.port ?? 993,
        username: data.username,
        mailboxes: (data.mailboxes ?? "INBOX")
          .split(",")
          .map((mailbox) => mailbox.trim())
          .filter(Boolean),
        email_capture: capture,
      },
      capture_status: captureStatus(capture.strategy),
    };
    store.streams.push(stream);
    return stream;
  },

  async addGithubStream(data) {
    await mockDelay();
    const stream = {
      id: crypto.randomUUID(),
      kind: "github",
      mode: data.mode ?? "capture",
      url: `https://github.com/${data.owner_repo}`,
      title: data.owner_repo,
      enabled: true,
      poll_interval_seconds: 3600,
      last_polled_at: null,
      last_success_at: null,
      consecutive_failures: 0,
      last_error: null,
      created_at: new Date().toISOString(),
      config: { repos: [data.owner_repo] },
    };
    store.streams.push(stream);
    return stream;
  },

  async addJiraStream(data) {
    await mockDelay();
    const siteHost = (() => { try { return new URL(data.site_url).hostname; } catch { return data.site_url; } })();
    const stream = {
      id: crypto.randomUUID(),
      kind: "jira",
      mode: data.mode ?? "capture",
      url: `${data.site_url.replace(/\/$/, "")}/${data.project}`,
      title: `${data.project} (${siteHost})`,
      enabled: true,
      poll_interval_seconds: 3600,
      last_polled_at: null,
      last_success_at: null,
      consecutive_failures: 0,
      last_error: null,
      created_at: new Date().toISOString(),
      config: {
        site_url: data.site_url,
        project: data.project,
        email: data.email,
        ...(data.jql ? { jql: data.jql } : {}),
      },
    };
    store.streams.push(stream);
    return stream;
  },

  async addPrivacyStream(data) {
    await mockDelay();
    const stream = {
      id: crypto.randomUUID(), kind: "privacy", mode: "capture" as const,
      url: "https://api.privacy.com/v1",
      title: "Privacy", enabled: true,
      poll_interval_seconds: 300, last_polled_at: null, last_success_at: null,
      consecutive_failures: 0, last_error: null, created_at: new Date().toISOString(),
      config: { environment: data.environment, history_start: data.history_start },
      sync_status: "queued" as const,
    };
    store.streams.push(stream);
    return stream;
  },

  async getPlaidConfig() { return { configured: false, environment: "sandbox" }; },
  async startPlaidSetup() { throw new Error("Plaid connection requires a configured backend."); },
  async getPlaidSetup() { throw new Error("Plaid connection requires a configured backend."); },
  async activatePlaidSetup() { throw new Error("Plaid connection requires a configured backend."); },
  async cancelPlaidSetup() {},

  async startSlackOAuth() {
    await mockDelay();
    throw { code: "UNAVAILABLE", message: "Slack OAuth is available only with the local API." };
  },

  async selectSlackChannels(id, data) {
    await mockDelay();
    const stream = store.streams.find((item) => item.id === id && item.kind === "slack");
    if (!stream) throw { code: "NOT_FOUND", message: `Slack stream ${id} not found` };
    stream.config = { ...(stream.config ?? {}), channel_ids: data.channel_ids };
    stream.enabled = true;
    return clone(stream);
  },

  async updateStream(id, data) {
    await mockDelay();
    const stream = store.streams.find((s) => s.id === id);
    if (!stream) throw { code: "NOT_FOUND", message: `Stream ${id} not found` };
    Object.assign(stream, data);
    return stream;
  },

  async updateEmailCapture(id, data: EmailCaptureUpdate) {
    await mockDelay();
    const stream = store.streams.find((item) => item.id === id);
    if (!stream) {
      throw { code: "NOT_FOUND", message: `Stream ${id} was not found` };
    }
    if (stream.kind !== "email") {
      throw { code: "NOT_EMAIL_STREAM", message: `Stream ${id} is not an email stream` };
    }
    const oldCapture = stream.config?.email_capture as EmailCaptureConfig | undefined;
    stream.config = {
      ...(stream.config ?? {}),
      email_capture: {
        strategy: data.strategy,
        initial_backfill_count: data.initial_backfill_count ?? oldCapture?.initial_backfill_count ?? 20,
      },
    };
    stream.capture_status = captureStatus(data.strategy, stream.capture_status ?? undefined);
    return clone(stream);
  },

  async deleteStream(id) {
    await mockDelay();
    store.streams = store.streams.filter((s) => s.id !== id);
  },

  async pollStream(id) {
    await mockDelay();
    const stream = store.streams.find((s) => s.id === id);
    if (!stream) throw { code: "NOT_FOUND", message: `Stream ${id} not found` };
    stream.last_polled_at = new Date().toISOString();
    stream.last_success_at = new Date().toISOString();
    stream.consecutive_failures = 0;
    stream.last_error = null;
    return stream;
  },

  async ingestUrl(url, title) {
    await mockDelay();
    const id = crypto.randomUUID();
    const doc: Document = {
      id,
      title: title ?? url,
      status: "pending",
      content_type: "text/html",
      normalized_content: null,
      summary: null,
      source_name: "url",
      source_meta: { url },
      url,
      stream_id: null,
      stream_kind: null,
      external_id: null,
      error_message: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    store.documents[id] = doc;
    return doc;
  },

  async ingestNote(title, content) {
    await mockDelay();
    const id = crypto.randomUUID();
    const doc: Document = {
      id,
      title,
      status: "pending",
      content_type: "text/markdown",
      normalized_content: content,
      summary: null,
      source_name: "note",
      source_meta: {},
      url: null,
      stream_id: null,
      stream_kind: null,
      external_id: null,
      error_message: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    store.documents[id] = doc;
    return doc;
  },

  async ingestFile(file) {
    await mockDelay();
    const id = crypto.randomUUID();
    const doc: Document = {
      id,
      title: file.name,
      status: "pending",
      content_type: file.type || "application/octet-stream",
      normalized_content: null,
      summary: null,
      source_name: "document",
      source_meta: { filename: file.name, size: file.size },
      url: null,
      stream_id: null,
      stream_kind: null,
      external_id: null,
      error_message: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    store.documents[id] = doc;
    return doc;
  },

  async archiveInboxItem(id) {
    await mockDelay();
    if (store.inboxMeta[id]) {
      store.inboxMeta[id].archived_at = new Date().toISOString();
      store.inboxMeta[id].snoozed_until = null;
      store.inboxMeta[id].resurfaced_at = null;
    }
  },

  async unarchiveInboxItem(id) {
    await mockDelay();
    if (store.inboxMeta[id]) store.inboxMeta[id].archived_at = null;
  },

  async archiveInboxItems(ids) {
    await mockDelay();
    return transitionInboxItems(ids, true);
  },

  async unarchiveInboxItems(ids) {
    await mockDelay();
    return transitionInboxItems(ids, false);
  },

  async snoozeInboxItem(id, until, expectedUntil) {
    await mockDelay();
    const meta = store.inboxMeta[id];
    if (!meta || meta.archived_at !== null || (meta.snoozed_until ?? null) !== expectedUntil) {
      mockError("INVALID_INBOX_TRANSITION", "Snooze schedule changed; refresh and try again");
    }
    if (new Date(until).getTime() <= Date.now()) {
      mockError("INVALID_SNOOZE_TIME", "Snoozed time must be in the future");
    }
    const normalized = new Date(until).toISOString();
    meta.snoozed_until = normalized;
    meta.resurfaced_at = null;
    return normalized;
  },

  async cancelInboxSnooze(id, expectedUntil) {
    await mockDelay();
    const meta = store.inboxMeta[id];
    if (!meta || meta.archived_at !== null || (meta.snoozed_until ?? null) !== expectedUntil) {
      mockError("INVALID_INBOX_TRANSITION", "Snooze schedule changed; refresh and try again");
    }
    meta.snoozed_until = null;
    meta.resurfaced_at = new Date().toISOString();
  },

  async listQuarantine(_stream, _cursor): Promise<QuarantineResponse> {
    await mockDelay();
    return { items: clone(store.quarantine), cursor: null };
  },

  async getQuarantineItem(ledgerId): Promise<QuarantineItem> {
    await mockDelay();
    const item = store.quarantine.find((q) => q.ledger_id === ledgerId);
    if (!item) throw { code: "NOT_FOUND", message: `Quarantine item ${ledgerId} not found` };
    return clone(item);
  },

  async admitQuarantined(ledgerId) {
    await mockDelay();
    store.quarantine = store.quarantine.filter((q) => q.ledger_id !== ledgerId);
  },

  async rejectQuarantined(ledgerId, _reason) {
    await mockDelay();
    const idx = store.quarantine.findIndex((q) => q.ledger_id === ledgerId);
    if (idx !== -1) {
      const [item] = store.quarantine.splice(idx, 1);
      if (item) store.rejected.push(item);
    }
  },

  async unrejectQuarantined(ledgerId) {
    await mockDelay();
    // Undo of a reject: restore the item from the rejected list to the queue.
    const idx = store.rejected.findIndex((q) => q.ledger_id === ledgerId);
    if (idx !== -1) {
      const [restored] = store.rejected.splice(idx, 1);
      if (restored) store.quarantine.push(restored);
    }
  },

  async getActivity() {
    await mockDelay();
    return { items: [], next_cursor: null, active: [], observed_at: new Date().toISOString(), history_started_at: null, worker_status: "online" };
  },

  async getConnections() { return { enabled: false, items: [], cursor: null }; },
  async getDocumentConnections() { return { enabled: false, items: [], cursor: null }; },
  async refreshConnections() { throw new Error("Connection review requires a connected backend."); },
  async reviewConnection() { throw new Error("Connection review requires a connected backend."); },

  async getProcessingQueue() {
    await mockDelay();
    return Object.values(store.documents).filter(
      (d) => d.status === "pending" || d.status === "processing" || d.status === "failed",
    );
  },
};

/** Create a mock client with fresh entity-curation state for each consumer. */
export function createMockDataClient(): DataClient {
  return { ...baseMockDataClient, ...createEntityCurationMethods() };
}

export const mockDataClient: DataClient = createMockDataClient();
