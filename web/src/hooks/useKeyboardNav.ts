import { useEffect } from "react";

interface KeyboardNavOptions {
  enabled?: boolean;
  onDown?: () => void;
  onUp?: () => void;
  onEnter?: () => void;
  onArchive?: () => void;
  onAdmit?: () => void;
  onReject?: () => void;
  onEscape?: () => void;
  onHelp?: () => void;
  onGoTo?: (key: string) => void;
}

export function useKeyboardNav({
  enabled = true,
  onDown,
  onUp,
  onEnter,
  onArchive,
  onAdmit,
  onReject,
  onEscape,
  onHelp,
  onGoTo,
}: KeyboardNavOptions) {
  useEffect(() => {
    if (!enabled) return;

    let goPending = false;
    let goTimer: ReturnType<typeof setTimeout> | null = null;

    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (
        target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.isContentEditable
      ) {
        return;
      }

      if (e.key === "?" && !e.metaKey) {
        e.preventDefault();
        onHelp?.();
        return;
      }

      if (goPending) {
        goPending = false;
        if (goTimer) clearTimeout(goTimer);
        onGoTo?.(e.key);
        return;
      }

      switch (e.key) {
        case "j":
          e.preventDefault();
          onDown?.();
          break;
        case "k":
          e.preventDefault();
          onUp?.();
          break;
        case "Enter":
          onEnter?.();
          break;
        case "e":
          onArchive?.();
          break;
        case "a":
          onAdmit?.();
          break;
        case "r":
          onReject?.();
          break;
        case "Escape":
          onEscape?.();
          break;
        case "g":
          goPending = true;
          goTimer = setTimeout(() => {
            goPending = false;
          }, 500);
          break;
      }
    };

    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [enabled, onDown, onUp, onEnter, onArchive, onAdmit, onReject, onEscape, onHelp, onGoTo]);
}
