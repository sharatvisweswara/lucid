import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { dataClient } from "./index";
import type {
  InboxSegment,
  LibraryFilters,
} from "./types";

export const queryKeys = {
  capabilities: ["capabilities"] as const,
  inbox: (segment: InboxSegment) => ["inbox", segment] as const,
  library: (filters: LibraryFilters) => ["library", filters] as const,
  document: (id: string) => ["document", id] as const,
  documentEntities: (id: string) => ["document", id, "entities"] as const,
  documentLinks: (id: string) => ["document", id, "links"] as const,
  entities: (query?: string, type?: string) => ["entities", query, type] as const,
  entity: (id: number) => ["entity", id] as const,
  streams: ["streams"] as const,
  settings: ["settings"] as const,
  processingQueue: ["processingQueue"] as const,
  search: (q: string, sourceType?: string) => ["search", q, sourceType] as const,
  answer: (q: string, sourceType?: string) => ["answer", q, sourceType] as const,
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

export function useInbox(segment: InboxSegment) {
  return useQuery({
    queryKey: queryKeys.inbox(segment),
    queryFn: () => dataClient.inbox(segment),
  });
}

export function useLibrary(filters: LibraryFilters) {
  return useQuery({
    queryKey: queryKeys.library(filters),
    queryFn: () => dataClient.library(filters),
  });
}

export function useDocument(id: string | null) {
  return useQuery({
    queryKey: queryKeys.document(id ?? ""),
    queryFn: () => dataClient.getDocument(id!),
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

export function useDocumentLinks(id: string | null) {
  return useQuery({
    queryKey: queryKeys.documentLinks(id ?? ""),
    queryFn: () => dataClient.getDocumentLinks(id!),
    enabled: !!id,
  });
}

export function useEntities(query?: string, type?: string) {
  return useQuery({
    queryKey: queryKeys.entities(query, type),
    queryFn: () => dataClient.getEntities(query, type),
  });
}

export function useEntity(id: number | null) {
  return useQuery({
    queryKey: queryKeys.entity(id ?? 0),
    queryFn: () => dataClient.getEntity(id!),
    enabled: id !== null,
  });
}

export function useStreams() {
  return useQuery({
    queryKey: queryKeys.streams,
    queryFn: () => dataClient.getStreams(),
  });
}

export function useSettings() {
  return useQuery({
    queryKey: queryKeys.settings,
    queryFn: () => dataClient.getSettings(),
  });
}

export function useProcessingQueue() {
  return useQuery({
    queryKey: queryKeys.processingQueue,
    queryFn: () => dataClient.getProcessingQueue(),
  });
}

export function useSearch(query: string, sourceType?: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.search(query, sourceType),
    queryFn: () => dataClient.search(query, 20, sourceType),
    enabled: enabled && query.length > 0,
  });
}

export function useAnswer(question: string, sourceType?: string, enabled = false) {
  return useQuery({
    queryKey: queryKeys.answer(question, sourceType),
    queryFn: () => dataClient.answer(question, sourceType),
    enabled: enabled && question.length > 0,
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

export function useAdmitInboxItem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.admitInboxItem(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}

export function useRejectInboxItem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      dataClient.rejectInboxItem(id, reason),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}

export function useReprocessDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => dataClient.reprocessDocument(id),
    onSuccess: (_data, id) => {
      void qc.invalidateQueries({ queryKey: queryKeys.document(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.library({}) });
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
    },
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
      data: { enabled?: boolean; poll_interval_seconds?: number };
    }) => dataClient.updateStream(id, data),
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
    },
  });
}

export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: Parameters<typeof dataClient.updateSettings>[0]) =>
      dataClient.updateSettings(data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.settings });
    },
  });
}
