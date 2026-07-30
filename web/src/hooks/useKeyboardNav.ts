import { useEffect } from "react";
import { GO_TO_ROUTES, KEYBOARD_SHORTCUTS, matchesShortcut } from "@/lib/keyboardShortcuts";

interface KeyboardNavOptions {
  enabled?: boolean;
  onDown?: () => void;
  onUp?: () => void;
  onEnter?: () => void;
  onArchive?: () => void;
  onMark?: () => void;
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
  onMark,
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

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.help)) {
        e.preventDefault();
        onHelp?.();
        return;
      }

      if (goPending) {
        goPending = false;
        if (goTimer) clearTimeout(goTimer);
        if (e.key in GO_TO_ROUTES) onGoTo?.(e.key);
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.moveDown)) {
        e.preventDefault();
        onDown?.();
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.moveUp)) {
        e.preventDefault();
        onUp?.();
        return;
      }

      if (e.key === "Enter") {
        onEnter?.();
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.archive)) {
        e.preventDefault();
        onArchive?.();
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.mark)) {
        e.preventDefault();
        onMark?.();
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.admit)) {
        onAdmit?.();
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.reject)) {
        onReject?.();
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.dismiss)) {
        onEscape?.();
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.goToPrefix)) {
        goPending = true;
        goTimer = setTimeout(() => {
          goPending = false;
        }, 500);
      }
    };

    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [enabled, onDown, onUp, onEnter, onArchive, onMark, onAdmit, onReject, onEscape, onHelp, onGoTo]);
}
