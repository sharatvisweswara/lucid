import { useSyncExternalStore } from "react";
import {
  DEFAULT_READER_PREFERENCES,
  READER_PREFERENCES_CHANGE_EVENT,
  READER_PREFERENCES_STORAGE_KEY,
  persistReaderPreferences,
  readReaderPreferences,
  sanitizeReaderPreferences,
  type ReaderPreferences,
} from "@/reader/readerPreferences";

const listeners = new Set<() => void>();
let currentPreferences: ReaderPreferences | null = null;
let listeningToWindow = false;

function preferencesEqual(left: ReaderPreferences, right: ReaderPreferences): boolean {
  return (
    left.fontSize === right.fontSize &&
    left.textWidth === right.textWidth &&
    left.spacing === right.spacing
  );
}

function getSnapshot(): ReaderPreferences {
  currentPreferences ??= readReaderPreferences();
  return currentPreferences;
}

function publish(next: ReaderPreferences): void {
  if (currentPreferences && preferencesEqual(currentPreferences, next)) return;
  currentPreferences = next;
  listeners.forEach((listener) => listener());
}

function refreshFromStorage(): void {
  publish(readReaderPreferences());
}

function onPreferenceEvent(event: Event): void {
  const detail = (event as CustomEvent<ReaderPreferences>).detail;
  publish(detail ? sanitizeReaderPreferences(detail) : readReaderPreferences());
}

function onStorage(event: StorageEvent): void {
  if (event.key === READER_PREFERENCES_STORAGE_KEY) refreshFromStorage();
}

function startWindowListeners(): void {
  if (listeningToWindow || typeof window === "undefined") return;
  window.addEventListener(READER_PREFERENCES_CHANGE_EVENT, onPreferenceEvent);
  window.addEventListener("storage", onStorage);
  listeningToWindow = true;
}

function stopWindowListeners(): void {
  if (!listeningToWindow || typeof window === "undefined") return;
  window.removeEventListener(READER_PREFERENCES_CHANGE_EVENT, onPreferenceEvent);
  window.removeEventListener("storage", onStorage);
  listeningToWindow = false;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  startWindowListeners();
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) stopWindowListeners();
  };
}

function setPreference<Key extends keyof ReaderPreferences>(
  key: Key,
  value: ReaderPreferences[Key],
): void {
  const next = persistReaderPreferences({ ...getSnapshot(), [key]: value });
  publish(next);
}

function reset(): void {
  const next = persistReaderPreferences({ ...DEFAULT_READER_PREFERENCES });
  publish(next);
}

export function useReaderPreferences() {
  const preferences = useSyncExternalStore(
    subscribe,
    getSnapshot,
    () => DEFAULT_READER_PREFERENCES as ReaderPreferences,
  );
  return { preferences, setPreference, reset };
}
