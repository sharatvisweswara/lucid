import { useCallback, useEffect, useState } from "react";
import type { TriageLabel } from "@/data/types";

export const SAVED_INBOX_VIEWS_STORAGE_KEY = "hermione-saved-inbox-views";
export const SAVED_INBOX_VIEWS_STORAGE_VERSION = 1;
const SAVED_INBOX_VIEWS_CHANGE_EVENT = "hermione:saved-inbox-views-change";

export type InboxViewSegment = "all" | "archived" | "snoozed";
export type InboxViewTriage = "all" | TriageLabel;

export interface SavedInboxViewFilters {
  segment: InboxViewSegment;
  triage: InboxViewTriage;
  stream?: string;
}

export interface SavedInboxView {
  id: string;
  name: string;
  filters: SavedInboxViewFilters;
  createdAt: number;
  updatedAt: number;
}

interface SavedInboxViewsEnvelope {
  version: typeof SAVED_INBOX_VIEWS_STORAGE_VERSION;
  views: SavedInboxView[];
}

export type SavedInboxViewMutation =
  | { ok: true; view: SavedInboxView }
  | { ok: false; error: string };

const TRIAGE_VALUES: readonly InboxViewTriage[] = [
  "all",
  "urgent",
  "needs-reply",
  "informational",
  "promotional",
];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isInboxViewFilters(value: unknown): value is SavedInboxViewFilters {
  if (!isRecord(value)) return false;
  const { segment, triage, stream } = value;
  return (
    (segment === "all" || segment === "archived" || segment === "snoozed") &&
    typeof triage === "string" &&
    TRIAGE_VALUES.includes(triage as InboxViewTriage) &&
    (stream === undefined || (typeof stream === "string" && stream.length > 0))
  );
}

function isSavedInboxView(value: unknown): value is SavedInboxView {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === "string" &&
    value.id.length > 0 &&
    typeof value.name === "string" &&
    value.name.trim().length > 0 &&
    isInboxViewFilters(value.filters) &&
    typeof value.createdAt === "number" &&
    Number.isFinite(value.createdAt) &&
    typeof value.updatedAt === "number" &&
    Number.isFinite(value.updatedAt)
  );
}

function readEnvelope(raw: string | null): SavedInboxViewsEnvelope | null {
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed) || parsed.version !== SAVED_INBOX_VIEWS_STORAGE_VERSION || !Array.isArray(parsed.views)) {
      return null;
    }
    return {
      version: SAVED_INBOX_VIEWS_STORAGE_VERSION,
      views: parsed.views.filter(isSavedInboxView),
    };
  } catch {
    return null;
  }
}

function storage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function loadInboxViews(): SavedInboxView[] {
  const envelope = readEnvelope(storage()?.getItem(SAVED_INBOX_VIEWS_STORAGE_KEY) ?? null);
  return envelope?.views ?? [];
}

function persistInboxViews(views: SavedInboxView[]): void {
  const target = storage();
  if (!target) return;
  try {
    target.setItem(
      SAVED_INBOX_VIEWS_STORAGE_KEY,
      JSON.stringify({ version: SAVED_INBOX_VIEWS_STORAGE_VERSION, views } satisfies SavedInboxViewsEnvelope),
    );
  } catch {
    // Browser storage is optional; the current session remains usable if it is unavailable.
  }
}

function notifyInboxViewsChanged(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(SAVED_INBOX_VIEWS_CHANGE_EVENT));
  }
}

function commitInboxViews(views: SavedInboxView[]): void {
  persistInboxViews(views);
  notifyInboxViewsChanged();
}

function duplicateName(views: SavedInboxView[], name: string, exceptId?: string): boolean {
  const normalized = name.toLocaleLowerCase();
  return views.some((view) => view.id !== exceptId && view.name.toLocaleLowerCase() === normalized);
}

function newId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `saved-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function buildInboxViewFilters(search: {
  segment?: string;
  triage?: string;
  stream?: string;
}): SavedInboxViewFilters {
  return {
    segment: search.segment === "archived" || search.segment === "snoozed" ? search.segment : "all",
    triage: TRIAGE_VALUES.includes(search.triage as InboxViewTriage)
      ? (search.triage as InboxViewTriage)
      : "all",
    ...(search.stream ? { stream: search.stream } : {}),
  };
}

export function toInboxViewSearch(filters: SavedInboxViewFilters): {
  segment?: string;
  triage?: string;
  stream?: string;
} {
  return {
    ...(filters.segment !== "all" ? { segment: filters.segment } : {}),
    ...(filters.triage !== "all" ? { triage: filters.triage } : {}),
    ...(filters.stream ? { stream: filters.stream } : {}),
  };
}

export function inboxViewFiltersEqual(
  left: SavedInboxViewFilters,
  right: SavedInboxViewFilters,
): boolean {
  return left.segment === right.segment && left.triage === right.triage && left.stream === right.stream;
}

export function saveInboxView(name: string, filters: SavedInboxViewFilters): SavedInboxViewMutation {
  const trimmedName = name.trim();
  if (!trimmedName) return { ok: false, error: "View name cannot be empty." };

  const views = loadInboxViews();
  if (duplicateName(views, trimmedName)) {
    return { ok: false, error: `A saved view named "${trimmedName}" already exists.` };
  }

  const now = Date.now();
  const view: SavedInboxView = {
    id: newId(),
    name: trimmedName,
    filters,
    createdAt: now,
    updatedAt: now,
  };
  commitInboxViews([...views, view]);
  return { ok: true, view };
}

export function renameInboxView(id: string, name: string): SavedInboxViewMutation {
  const trimmedName = name.trim();
  if (!trimmedName) return { ok: false, error: "View name cannot be empty." };

  const views = loadInboxViews();
  const current = views.find((view) => view.id === id);
  if (!current) return { ok: false, error: "Saved view no longer exists." };
  if (duplicateName(views, trimmedName, id)) {
    return { ok: false, error: `A saved view named "${trimmedName}" already exists.` };
  }

  const view = { ...current, name: trimmedName, updatedAt: Date.now() };
  commitInboxViews(views.map((candidate) => (candidate.id === id ? view : candidate)));
  return { ok: true, view };
}

export function deleteInboxView(id: string): boolean {
  const views = loadInboxViews();
  if (!views.some((view) => view.id === id)) return false;
  commitInboxViews(views.filter((view) => view.id !== id));
  return true;
}

function subscribeToInboxViews(listener: () => void): () => void {
  if (typeof window === "undefined") return () => undefined;
  const onStorage = (event: StorageEvent) => {
    if (event.key === SAVED_INBOX_VIEWS_STORAGE_KEY) listener();
  };
  window.addEventListener("storage", onStorage);
  window.addEventListener(SAVED_INBOX_VIEWS_CHANGE_EVENT, listener);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(SAVED_INBOX_VIEWS_CHANGE_EVENT, listener);
  };
}

export function useSavedInboxViews() {
  const [views, setViews] = useState<SavedInboxView[]>(loadInboxViews);

  useEffect(() => subscribeToInboxViews(() => setViews(loadInboxViews())), []);

  const save = useCallback((name: string, filters: SavedInboxViewFilters) => saveInboxView(name, filters), []);
  const rename = useCallback((id: string, name: string) => renameInboxView(id, name), []);
  const remove = useCallback((id: string) => deleteInboxView(id), []);

  return { views, save, rename, remove };
}
