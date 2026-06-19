import { useSyncExternalStore } from "react";
import type { CitedChunk } from "@/data/types";

/**
 * Transient citation-jump target. When a user clicks a `CitedChunk` in the Ask
 * or Chat experience, the chunk is recorded here; the document detail pane
 * consumes it once the matching document has rendered, scrolling to and
 * briefly highlighting the cited chunk. The target is single-use — it is
 * cleared immediately after the detail pane acts on it.
 *
 * This is ephemeral UI state (not URL state) by design: the selected document
 * is already tracked in the URL via `useSelectedId`, while the jump target is a
 * one-shot scroll/highlight cue that should not survive a reload.
 */

export type CitationJumpTarget = CitedChunk;

let currentTarget: CitationJumpTarget | null = null;
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getSnapshot(): CitationJumpTarget | null {
  return currentTarget;
}

/** Record a citation click so the detail pane can jump to it. */
export function requestCitationJump(chunk: CitedChunk): void {
  currentTarget = chunk;
  emit();
}

/** Clear the pending target. Called by the detail pane after acting on it. */
export function clearCitationJump(): void {
  if (currentTarget === null) return;
  currentTarget = null;
  emit();
}

export function useCitationJump(): {
  target: CitationJumpTarget | null;
  jump: (chunk: CitedChunk) => void;
  clear: () => void;
} {
  const target = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  return { target, jump: requestCitationJump, clear: clearCitationJump };
}
