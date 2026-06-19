import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface UndoToastProps {
  /** Short past-tense label, e.g. "Archived" or "Rejected". */
  message: string;
  /** Called when the user clicks Undo or presses 'u' while the toast is open. */
  onUndo: () => void;
  /** Called when the toast auto-dismisses or is closed. */
  onDismiss: () => void;
  /** Auto-dismiss delay in ms. Defaults to 5000. */
  duration?: number;
}

/**
 * Transient confirmation toast with an Undo affordance.
 *
 * Renders a fixed-position pill near the bottom of the viewport, auto-dismisses
 * after `duration` ms, and binds the 'u' key to trigger Undo while visible.
 * Business logic (which mutation to call) is owned by the parent; this
 * component only fires `onUndo` / `onDismiss`.
 */
export function UndoToast({ message, onUndo, onDismiss, duration = 5000 }: UndoToastProps) {
  const undoRef = useRef(onUndo);
  const dismissRef = useRef(onDismiss);
  useEffect(() => {
    undoRef.current = onUndo;
    dismissRef.current = onDismiss;
  }, [onUndo, onDismiss]);

  useEffect(() => {
    const timer = window.setTimeout(() => dismissRef.current(), duration);
    return () => window.clearTimeout(timer);
  }, [duration]);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.key === "u" && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        undoRef.current();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const handleUndo = () => undoRef.current();

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "pointer-events-auto fixed bottom-6 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3",
        "rounded-full border border-outline-variant bg-surface-container-high px-4 py-2 shadow-lg",
        "font-label text-body-sm text-on-surface",
      )}
    >
      <span>{message}</span>
      <span className="text-outline">·</span>
      <Button
        type="button"
        size="sm"
        variant="ghost"
        className="h-6 px-2 text-primary hover:bg-surface-container"
        onClick={handleUndo}
      >
        Undo
        <kbd className="ml-1 rounded border border-outline-variant bg-surface-container px-1 font-mono text-[10px] font-semibold leading-none text-on-surface-variant">
          u
        </kbd>
      </Button>
    </div>
  );
}
