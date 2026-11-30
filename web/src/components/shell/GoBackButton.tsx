import { useEffect } from "react";
import { useCanGoBack, useRouter } from "@tanstack/react-router";
import { matchesGoBack } from "@/lib/keyboardShortcuts";
import { Icon } from "@/components/ui/icon";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";

function isMacPlatform() {
  return /Mac|iPhone|iPad|iPod/.test(navigator.platform);
}

export function GoBackButton() {
  const router = useRouter();
  const canGoBack = useCanGoBack();
  const mac = isMacPlatform();
  const shortcut = mac ? "Command+[" : "Alt+Left";

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || !matchesGoBack(event, mac)) return;
      const target = event.target;
      if (
        target instanceof HTMLElement &&
        (target.closest("input, textarea, select, [contenteditable]:not([contenteditable='false']), [role='textbox']") ||
          target.isContentEditable)
      ) return;
      // Leave open overlays and their keyboard handling alone.
      const overlayOpen = Array.from(document.querySelectorAll(
        '[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"][data-state="open"]',
      )).some((overlay) => !overlay.closest('[inert], [hidden], [data-state="closed"]'));
      if (overlayOpen) return;
      // Cancel the browser's default traversal as well, including at the app's
      // first entry, so one chord cannot go twice or leave the app.
      event.preventDefault();
      if (!event.repeat && canGoBack) router.history.back();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [router, canGoBack, mac]);

  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            aria-label="Go back"
            aria-keyshortcuts={mac ? "Meta+[" : "Alt+ArrowLeft"}
            aria-disabled={!canGoBack}
            title={`Go back (${shortcut})`}
            onClick={() => { if (canGoBack) router.history.back(); }}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary aria-disabled:cursor-default aria-disabled:opacity-40 aria-disabled:hover:bg-transparent"
          >
            <Icon name="arrow_back" className="text-base" />
          </button>
        </TooltipTrigger>
        <TooltipContent>Go back ({shortcut})</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
