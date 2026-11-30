import { useEffect } from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { dataClient } from "./index";
import type {
  ActivityFilters,
  ChatConversation,
  ChatStreamEvent,
  ChatMessage,
  ChatTurnSubmission,
  InboxSegment,
  IntelligenceMode,
  IntelligenceSession,
  LibraryFilters,
  QueryScope,
  EmailCaptureConfig,
  EmailCaptureUpdate,
  SendChatMessageResponse,
  StreamMode,
} from "./types";

export const queryKeys = {
  capabilities: ["capabilities"] as const,
  inbox: (segment: InboxSegment, label?: string) => ["inbox", segment, label] as const,
  library: (filters: LibraryFilters, cursor?: string) => ["library", filters, cursor] as const,
  document: (id: string) => ["document", id] as const,
  documentEntities: (id: string) => ["document", id, "entities"] as const,
  documentLinks: (id: string) => ["document", id, "links"] as const,
  entities: (query?: string, type?: string, limit?: number) =>
    ["entities", query, type, limit] as const,
  entity: (id: number) => ["entity", id] as const,
  streams: ["streams"] as const,
  processingQueue: ["processingQueue"] as const,
  intelligenceSession: (id: string) => ["intelligenceSession", id] as const,
  chatConversation: (id: string) => ["chatConversation", id] as const,
  recentIntelligence: ["recentIntelligence"] as const,
};

export function useCapabilities(
  options?: Partial<UseQueryOptions<Awaited<ReturnType<typeof dataClient.capabilities>>>>,
) {
  return useQuery({
    queryKey: queryKeys.capabilities,
    queryFn: () => dataClient.capabilities(),
    ...options,
  });
}

export function useInbox(segment: InboxSegment, label?: string) {
  return useQuery({
    queryKey: queryKeys.inbox(segment, label),
    queryFn: () => dataClient.inbox(segment, undefined, undefined, label),
    refetchInterval: segment === "all" ? 60_000 : false,
  });
}

export function useLibrary(
  filters: LibraryFilters,
  options?: Partial<UseQueryOptions<Awaited<ReturnType<typeof dataClient.library>>>>,
  cursor?: string,
) {
  return useQuery({
    queryKey: queryKeys.library(filters, cursor),
    queryFn: () => dataClient.library(filters, cursor),
    refetchInterval: (query) => query.state.data?.items.some(doc => isProcessing(doc.status)) ? 3000 : false,
    ...options,
  });
}

function isProcessing(status?: string) {
  return status === "pending" || status === "processing";
}

export function useDocument(id: string | null) {
  return useQuery({
    queryKey: queryKeys.document(id ?? ""),
    queryFn: () => dataClient.getDocument(id!),
    refetchInterval: (query) => isProcessing(query.state.data?.status) ? 3000 : false,
    enabled: !!id,
  });
}

export function useDocumentEntities(id: string | null) {
  return useQuery({
    queryKey: queryKeys.documentEntities(id ?? ""),
    queryFn: () => dataClient.getDocumentEntities(id!),
    enabled: !!id,
  });
}

export function useDocumentUnderstanding(id: string, documentStatus?: string) {
  const qc = useQueryClient();
  const result = useQuery({
    queryKey: ["document", id, "understanding"],
    queryFn: () => dataClient.getDocumentUnderstanding(id),
    refetchInterval: (query) => isProcessing(documentStatus) || ["queued", "running"].includes(query.state.data?.status ?? "")
      ? 3000 : false,
  });
  const status = result.data?.status;
  useEffect(() => {
    if (status && ["succeeded", "partial", "failed", "cancelled", "interrupted"].includes(status)) {
      void qc.invalidateQueries({ queryKey: queryKeys.document(id), exact: true });
      void qc.invalidateQueries({ queryKey: queryKeys.documentEntities(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.documentLinks(id) });
      void qc.invalidateQueries({ queryKey: ["entities"] });
      void qc.invalidateQueries({ queryKey: ["document-connections", id] });
      void qc.invalidateQueries({ queryKey: ["connections"] });
      void qc.invalidateQueries({ queryKey: ["intelligenceSession"] });
      void qc.invalidateQueries({ queryKey: ["recentIntelligence"] });
    }
  }, [id, status, qc]);
  return result;
}

export function useRetryUnderstanding(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (stage: "all" | "extraction" | "summary" | "entities" = "all") => dataClient.retryDocumentUnderstanding(id, stage),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.document(id) });
      invalidateAfterIngest(qc);
    },
  });
}

export function useDocumentLinks(id: string | null) {
  return useQuery({
    queryKey: queryKeys.documentLinks(id ?? ""),
    queryFn: () => dataClient.getDocumentLinks(id!),
    enabled: !!id,
  });
}

export function useEntities(
  query?: string,
  type?: string,
  limit?: number,
  options?: Partial<UseQueryOptions<Awaited<ReturnType<typeof dataClient.getEntities>>>>,
) {
  return useQuery({
    queryKey: queryKeys.entities(query, type, limit),
    queryFn: () => dataClient.getEntities(query, type, limit),
    ...options,
  });
}

export function useEntity(id: number | null) {
  return useQuery({
    queryKey: queryKeys.entity(id ?? 0),
    queryFn: () => dataClient.getEntity(id!),
    enabled: id !== null,
  });
}

function errorMessage(error: unknown): string {
  if (typeof error === "object" && error !== null && "message" in error) {
    const message = (error as { message?: unknown }).message;
    if (typeof message === "string") return message;
  }
  return "Entity curation failed.";
}

export { errorMessage as entityCurationErrorMessage };

export function useAddEntityAlias() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ entityId, name }: { entityId: number; name: string }) =>
      dataClient.addEntityAlias(entityId, name),
    onSuccess: (result, variables) => {
      void qc.invalidateQueries({ queryKey: ["entities"] });
      void qc.invalidateQueries({ queryKey: queryKeys.entity(variables.entityId) });
      if (result.entity.entity_id !== variables.entityId) {
        void qc.invalidateQueries({ queryKey: queryKeys.entity(result.entity.entity_id) });
      }
    },
  });
}

export function useRemoveEntityAlias() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ entityId, aliasId }: { entityId: number; aliasId: number }) =>
      dataClient.removeEntityAlias(entityId, aliasId),
    onSuccess: (result, variables) => {
      void qc.invalidateQueries({ queryKey: ["entities"] });
      void qc.invalidateQueries({ queryKey: queryKeys.entity(variables.entityId) });
      if (result.entity.entity_id !== variables.entityId) {
        void qc.invalidateQueries({ queryKey: queryKeys.entity(result.entity.entity_id) });
      }
    },
  });
}

export function useMergeEntities() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      sourceId,
      targetEntityId,
      idempotencyKey,
      affectedDocumentIds: _affectedDocumentIds,
    }: {
      sourceId: number;
      targetEntityId: number;
      idempotencyKey: string;
      /** The source detail already identifies every document whose entity rows move. */
      affectedDocumentIds: string[];
    }) => dataClient.mergeEntities(sourceId, targetEntityId, idempotencyKey),
    onSuccess: (result, variables) => {
      const canonicalId = result.entity.entity_id;
      void qc.invalidateQueries({ queryKey: ["entities"] });
      void qc.invalidateQueries({ queryKey: queryKeys.entity(variables.sourceId) });
      void qc.invalidateQueries({ queryKey: queryKeys.entity(canonicalId) });
      if (variables.targetEntityId !== canonicalId) {
        void qc.invalidateQueries({ queryKey: queryKeys.entity(variables.targetEntityId) });
      }
      for (const documentId of new Set(variables.affectedDocumentIds)) {
        void qc.invalidateQueries({ queryKey: queryKeys.documentEntities(documentId) });
      }
      const scopedIds = new Set([
        String(variables.sourceId),
        String(variables.targetEntityId),
        String(canonicalId),
      ]);
      void qc.invalidateQueries({
        predicate: (query) => {
          if (query.queryKey[0] !== "library") return false;
          const filters = query.queryKey[1] as { entity?: string } | undefined;
          return !!filters?.entity && scopedIds.has(filters.entity);
        },
      });
      void qc.invalidateQueries({
        predicate: (query) => {
          if (query.queryKey[0] !== "intelligenceSession") return false;
          const session = query.state.data as IntelligenceSession | undefined;
          return !!session?.scope?.entity && scopedIds.has(session.scope.entity);
        },
      });
    },
  });
}

export function useStreams() {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: queryKeys.streams,
    queryFn: () => dataClient.getStreams(),
    refetchInterval: (state) => state.state.data?.some(
      (stream) => stream.sync_status === "queued" || stream.sync_status === "running",
    ) ? 2000 : false,
  });
  useEffect(() => {
    if (query.dataUpdatedAt) invalidateAfterIngest(qc);
  }, [qc, query.dataUpdatedAt]);
  return query;
}

export function useProcessingQueue() {
  return useQuery({
    queryKey: queryKeys.processingQueue,
    queryFn: () => dataClient.getProcessingQueue(),
    refetchInterval: (query) => query.state.data?.some(doc => isProcessing(doc.status)) ? 3000 : false,
  });
}

export function useCreateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mode, query, scope }: { mode: IntelligenceMode; query: string; scope?: QueryScope }) =>
      dataClient.createSession(mode, query, scope),
    onSuccess: (session) => {
      qc.setQueryData(queryKeys.intelligenceSession(session.id), session);
      void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
    },
  });
}

/**
 * Fetch a single intelligence session, polling while it computes.
 *
 * Polls every 1.5s while the session is pending/processing and stops once it
 * settles, refreshing the recent rail when it does.
 */
export function useIntelligenceSession(id: string | null) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: queryKeys.intelligenceSession(id ?? ""),
    queryFn: async () => {
      const session = await dataClient.getSession(id!);
      if (session.status === "ready" || session.status === "failed") {
        void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
      }
      return session;
    },
    enabled: !!id,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "pending" || status === "processing" ? 1500 : false;
    },
  });
}

export function useRedoSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.redoSession(id),
    onSuccess: (session: IntelligenceSession) => {
      qc.setQueryData(queryKeys.intelligenceSession(session.id), session);
      void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
    },
  });
}

export function useChat() {
  return useMutation({
    mutationFn: ({ messages, sourceType }: { messages: ChatMessage[]; sourceType?: string }) =>
      dataClient.chat(messages, sourceType),
  });
}

export function useCreateChatConversation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (message: string) => dataClient.createChatConversation(message),
    onSuccess: (conversation: ChatConversation) => {
      qc.setQueryData(queryKeys.chatConversation(conversation.id), conversation);
      void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
    },
  });
}

export function useChatConversation(id: string | null) {
  return useQuery({
    queryKey: queryKeys.chatConversation(id ?? ""),
    queryFn: () => dataClient.getChatConversation(id!),
    enabled: !!id,
    refetchInterval: (query) => {
      const status = (query.state.data as ChatConversation | undefined)?.active_turn?.status;
      return status && ["queued", "running", "cancel_requested"].includes(status) ? 2_000 : false;
    },
  });
}

export function useSendChatMessage(id: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (message: string) => dataClient.sendChatMessage(id!, message),
    onSuccess: (result: SendChatMessageResponse) => {
      qc.setQueryData(queryKeys.chatConversation(result.conversation.id), result.conversation);
      void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
    },
  });
}

export function useStreamChatMessage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      conversationId,
      message,
      onEvent,
      profileId,
    }: {
      conversationId: string | null;
      message: string;
      profileId?: string;
      onEvent?: (event: ChatStreamEvent) => void;
    }) =>
      dataClient.streamChatMessage(conversationId, message, (event) => {
        if (event.event === "message_started") {
          qc.setQueryData(
            queryKeys.chatConversation(event.data.conversation.id),
            event.data.conversation,
          );
        }
        if (
          event.event === "message_completed" ||
          event.event === "message_failed" ||
          event.event === "message_cancelled"
        ) {
          qc.setQueryData(
            queryKeys.chatConversation(event.data.conversation.id),
            event.data.conversation,
          );
          void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
        }
        onEvent?.(event);
      }, profileId),
  });
}

export function useResumeChatTurn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      turnId,
      onEvent,
      afterSequence,
      signal,
    }: {
      turnId: string;
      onEvent?: (event: ChatStreamEvent) => void;
      afterSequence?: number;
      signal?: AbortSignal;
    }) =>
      dataClient.resumeChatTurn(
        turnId,
        (event) => {
          if (
            event.event === "message_completed" ||
            event.event === "message_failed" ||
            event.event === "message_cancelled"
          ) {
            qc.setQueryData(
              queryKeys.chatConversation(event.data.conversation.id),
              event.data.conversation,
            );
            void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
          }
          onEvent?.(event);
        },
        afterSequence,
        signal,
      ),
  });
}

export function useCancelChatTurn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (turnId: string) => dataClient.cancelChatTurn(turnId),
    onSuccess: (result: ChatTurnSubmission) => {
      qc.setQueryData(queryKeys.chatConversation(result.conversation.id), result.conversation);
    },
  });
}

export function useRetryChatTurn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (turnId: string) => dataClient.retryChatTurn(turnId),
    onSuccess: (result: ChatTurnSubmission) => {
      qc.setQueryData(queryKeys.chatConversation(result.conversation.id), result.conversation);
      void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
    },
  });
}

export function useRetryChatMessage(id: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (messageId: string) => dataClient.retryChatMessage(id!, messageId),
    onSuccess: (result: SendChatMessageResponse) => {
      qc.setQueryData(queryKeys.chatConversation(result.conversation.id), result.conversation);
      void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
    },
  });
}

export function useRecentIntelligence() {
  return useQuery({
    queryKey: queryKeys.recentIntelligence,
    queryFn: () => dataClient.getRecentIntelligence(),
  });
}

export function useArchiveInboxItem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.archiveInboxItem(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}

export function useUnarchiveInboxItem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.unarchiveInboxItem(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}

export function useArchiveInboxItems() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ids: string[]) => dataClient.archiveInboxItems(ids),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}

export function useUnarchiveInboxItems() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ids: string[]) => dataClient.unarchiveInboxItems(ids),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}

export function useSnoozeInboxItem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, until, expectedUntil }: { id: string; until: string; expectedUntil: string | null }) =>
      dataClient.snoozeInboxItem(id, until, expectedUntil),
    onSuccess: (_until, variables) => {
      void qc.invalidateQueries({ queryKey: ["inbox"] });
      void qc.invalidateQueries({ queryKey: queryKeys.document(variables.id) });
    },
  });
}

export function useCancelInboxSnooze() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, expectedUntil }: { id: string; expectedUntil: string }) =>
      dataClient.cancelInboxSnooze(id, expectedUntil),
    onSuccess: (_result, variables) => {
      void qc.invalidateQueries({ queryKey: ["inbox"] });
      void qc.invalidateQueries({ queryKey: queryKeys.document(variables.id) });
    },
  });
}

export function useQuarantine(stream?: string) {
  return useQuery({
    queryKey: ["quarantine", stream],
    queryFn: () => dataClient.listQuarantine(stream),
  });
}

export function useQuarantineItem(ledgerId: number | null) {
  return useQuery({
    queryKey: ["quarantine", ledgerId],
    queryFn: () => dataClient.getQuarantineItem(ledgerId!),
    enabled: ledgerId !== null,
  });
}

export function useAdmitQuarantined() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ledgerId: number) => dataClient.admitQuarantined(ledgerId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["quarantine"] });
    },
  });
}

export function useRejectQuarantined() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ ledgerId, reason }: { ledgerId: number; reason: string }) =>
      dataClient.rejectQuarantined(ledgerId, reason),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["quarantine"] });
    },
  });
}

export function useUnrejectQuarantined() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ledgerId: number) => dataClient.unrejectQuarantined(ledgerId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["quarantine"] });
    },
  });
}

export function useReprocessDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.reprocessDocument(id),
    onSuccess: (_data, id) => {
      void qc.invalidateQueries({ queryKey: queryKeys.document(id) });
      void qc.invalidateQueries({ queryKey: ["library"] });
      void qc.invalidateQueries({ queryKey: ["inbox"] });
      void qc.invalidateQueries({ queryKey: queryKeys.processingQueue });
    },
  });
}

export function useDeleteDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.deleteDocument(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["library"] });
      void qc.invalidateQueries({ queryKey: ["inbox"] });
      void qc.invalidateQueries({ queryKey: ["connections"] });
      void qc.invalidateQueries({ queryKey: ["document-connections"] });
      void qc.invalidateQueries({ queryKey: ["intelligenceSession"] });
      void qc.invalidateQueries({ queryKey: ["recentIntelligence"] });
    },
  });
}

function invalidateAfterIngest(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: ["inbox"] });
  void qc.invalidateQueries({ queryKey: ["library"] });
  void qc.invalidateQueries({ queryKey: queryKeys.processingQueue });
}

export function useIngestNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ title, content }: { title: string; content: string }) =>
      dataClient.ingestNote(title, content),
    onSuccess: () => invalidateAfterIngest(qc),
  });
}

export function useIngestUrl() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ url, title }: { url: string; title?: string }) =>
      dataClient.ingestUrl(url, title),
    onSuccess: () => invalidateAfterIngest(qc),
  });
}

export function useIngestFile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => dataClient.ingestFile(file),
    onSuccess: () => invalidateAfterIngest(qc),
  });
}

export function usePollStream() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.pollStream(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
    },
  });
}

export function useUpdateStream() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      data,
    }: {
      id: string;
      data: { enabled?: boolean; poll_interval_seconds?: number; mode?: StreamMode };
    }) => dataClient.updateStream(id, data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
    },
  });
}

export function useUpdateEmailCapture() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: EmailCaptureUpdate }) =>
      dataClient.updateEmailCapture(id, data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
    },
  });
}

export function useAddStream() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: {
      kind: string;
      url: string;
      title?: string;
    }) => dataClient.addStream(data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
      invalidateAfterIngest(qc);
    },
  });
}

export function useAddEmailStream() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: {
      host: string;
      port?: number;
      username: string;
      password: string;
      mailboxes?: string;
      email_capture?: EmailCaptureConfig;
    }) =>
      dataClient.addEmailStream(data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
      invalidateAfterIngest(qc);
    },
  });
}

export function useAddGithubStream() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { owner_repo: string; token: string }) =>
      dataClient.addGithubStream(data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
      invalidateAfterIngest(qc);
    },
  });
}

export function useAddJiraStream() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { site_url: string; project: string; email: string; token: string; jql?: string }) =>
      dataClient.addJiraStream(data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
      invalidateAfterIngest(qc);
    },
  });
}

export function useAddPrivacyStream() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { token: string; environment: "live"; history_start: string }) =>
      dataClient.addPrivacyStream(data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
      invalidateAfterIngest(qc);
    },
  });
}

export function useStartSlackOAuth() {
  return useMutation({
    mutationFn: () => dataClient.startSlackOAuth(),
  });
}

export function useSelectSlackChannels() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, channelIds }: { id: string; channelIds: string[] }) =>
      dataClient.selectSlackChannels(id, { channel_ids: channelIds }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
      invalidateAfterIngest(qc);
    },
  });
}

export function useDeleteStream() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.deleteStream(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.streams });
    },
  });
}


// A shared unfiltered query powers both the global indicator and the Now overview.
// History pages refresh only at the live head; stable cursors keep older reading in place.
export function useActivity(filters: ActivityFilters = {}, enabled = true) {
  return useQuery({
    queryKey: ["activity", filters],
    queryFn: ({ signal }) => dataClient.getActivity(filters, signal),
    enabled,
    refetchInterval: filters.before ? false : 3_000,
    retry: 1,
  });
}


export function useCorrectUnderstanding(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (request: import("./types").CorrectionRequest) => dataClient.correctDocumentUnderstanding(id, request),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["document", id] }),
        qc.invalidateQueries({ queryKey: ["library"] }),
        qc.invalidateQueries({ queryKey: ["inbox"] }),
        qc.invalidateQueries({ queryKey: ["entities"] }),
        qc.invalidateQueries({ queryKey: ["search"] }),
        qc.invalidateQueries({ queryKey: ["document-connections"] }),
        qc.invalidateQueries({ queryKey: ["connections"] }),
        qc.invalidateQueries({ queryKey: ["recentIntelligence"] }),
        qc.invalidateQueries({ queryKey: ["intelligenceSession"] }),
      ]);
    },
  });
}


export function useConnections(state = "open", cursor?: string) {
  return useQuery({ queryKey: ["connections", state, cursor], queryFn: () => dataClient.getConnections(state, cursor), refetchInterval: query => query.state.data?.enabled && state === "open" ? 10000 : false });
}
export function useDocumentConnections(id: string, cursor?: string) {
  return useQuery({ queryKey: ["document-connections", id, cursor], queryFn: () => dataClient.getDocumentConnections(id, cursor),
    refetchInterval: query => query.state.data?.coverage?.pending ? 3000 : false });
}
export function useReviewConnection() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: ({ id, request }: { id: string; request: import("./types").ConnectionReview }) => dataClient.reviewConnection(id, request),
    onSuccess: async () => { await Promise.all([
      qc.invalidateQueries({ queryKey: ["connections"] }), qc.invalidateQueries({ queryKey: ["document-connections"] }),
      qc.invalidateQueries({ queryKey: ["search"] }), qc.invalidateQueries({ queryKey: ["recentIntelligence"] }),
      qc.invalidateQueries({ queryKey: ["intelligenceSession"] }),
    ]); } });
}
export function useRefreshConnections(id: string) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: () => dataClient.refreshConnections(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["document-connections", id] }) });
}
