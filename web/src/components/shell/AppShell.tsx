import { useEffect, useState, type ReactNode } from "react";
import { CommandCenter } from "./CommandCenter";
import { CommandPalette } from "./CommandPalette";
import { KeyboardHelp } from "./KeyboardHelp";
import { LeftRail } from "./LeftRail";
import { ResizeHandle } from "./ResizeHandle";
import { TopBar } from "./TopBar";
import { ItemDetailPane, type DetailMode } from "@/components/detail/ItemDetailPane";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";
import { cn } from "@/lib/utils";

const clamp = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value));

interface AppShellProps {
  title: string;
  children: ReactNode;
  detailMode: DetailMode;
  scrollToChunkId?: number | null;
  showDetail?: boolean;
  layout?: "standard" | "inbox";
}

const RAIL_KEY = "hermione-rail-collapsed";
const DETAIL_KEY = "hermione-detail-collapsed";
const RAIL_WIDTH_KEY = "hermione-rail-width";
const DETAIL_WIDTH_KEY = "hermione-detail-width";
const INBOX_LIST_WIDTH_KEY = "hermione-inbox-list-width";
const RAIL_MIN = 200;
const RAIL_MAX = 420;
const RAIL_DEFAULT = 260;
const DETAIL_MIN = 320;
const DETAIL_MAX = 720;
const DETAIL_DEFAULT = 480;
const INBOX_LIST_MIN = 320;
const INBOX_LIST_MAX = 720;
const INBOX_LIST_DEFAULT = 600;

const readStoredWidth = (key: string, min: number, max: number, fallback: number) => {
  const stored = Number(localStorage.getItem(key));
  return stored >= min && stored <= max ? stored : fallback;
};

export function AppShell({
  title,
  children,
  detailMode,
  scrollToChunkId,
  showDetail = true,
  layout = "standard",
}: AppShellProps) {
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const [railCollapsed, setRailCollapsed] = useState(
    () => localStorage.getItem(RAIL_KEY) === "true",
  );
  const [detailCollapsed] = useState(
    () => localStorage.getItem(DETAIL_KEY) === "true",
  );
  const [commandOpen, setCommandOpen] = useState(false);
  const [commandCenterOpen, setCommandCenterOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [narrow, setNarrow] = useState(window.innerWidth < 1100);
  const [veryNarrow, setVeryNarrow] = useState(window.innerWidth < 820);
  const [railWidth, setRailWidth] = useState(() =>
    readStoredWidth(RAIL_WIDTH_KEY, RAIL_MIN, RAIL_MAX, RAIL_DEFAULT),
  );
  const [detailWidth, setDetailWidth] = useState(() =>
    readStoredWidth(DETAIL_WIDTH_KEY, DETAIL_MIN, DETAIL_MAX, DETAIL_DEFAULT),
  );
  const [inboxListWidth, setInboxListWidth] = useState(() =>
    readStoredWidth(INBOX_LIST_WIDTH_KEY, INBOX_LIST_MIN, INBOX_LIST_MAX, INBOX_LIST_DEFAULT),
  );
  const [resizing, setResizing] = useState(false);

  useEffect(() => {
    localStorage.setItem(RAIL_KEY, String(railCollapsed));
  }, [railCollapsed]);

  useEffect(() => {
    localStorage.setItem(DETAIL_KEY, String(detailCollapsed));
  }, [detailCollapsed]);

  useEffect(() => {
    localStorage.setItem(RAIL_WIDTH_KEY, String(railWidth));
  }, [railWidth]);

  useEffect(() => {
    localStorage.setItem(DETAIL_WIDTH_KEY, String(detailWidth));
  }, [detailWidth]);

  useEffect(() => {
    localStorage.setItem(INBOX_LIST_WIDTH_KEY, String(inboxListWidth));
  }, [inboxListWidth]);

  useEffect(() => {
    const onResize = () => {
      setNarrow(window.innerWidth < 1100);
      setVeryNarrow(window.innerWidth < 820);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setCommandOpen(true);
      }
      if (e.key === "/" && !(e.target as HTMLElement).matches("input, textarea")) {
        e.preventDefault();
        setCommandOpen(true);
      }
      if (e.key === "?" && !(e.target as HTMLElement).matches("input, textarea")) {
        e.preventDefault();
        setHelpOpen(true);
      }
      if (e.key === "c" && !(e.target as HTMLElement).matches("input, textarea, [contenteditable]")) {
        e.preventDefault();
        setCommandCenterOpen(true);
      }
      if (e.key === "Escape") {
        setCommandOpen(false);
        setHelpOpen(false);
        if (selectedId) setSelected(null);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [selectedId, setSelected]);

  const effectiveRailCollapsed = veryNarrow || railCollapsed;
  const detailVisible = showDetail && !detailCollapsed && selectedId;
  const inboxLayout = layout === "inbox";

  return (
    <div
      className={cn(
        "relative flex h-screen overflow-hidden",
        resizing && "cursor-col-resize select-none",
      )}
    >
      <div className="paper-texture paper-texture-shell fixed inset-0" aria-hidden />
      <LeftRail
        collapsed={effectiveRailCollapsed}
        onToggleCollapse={() => setRailCollapsed((c) => !c)}
        width={railWidth}
        resizing={resizing}
        onOpenCommand={() => setCommandOpen(true)}
      />
      {!effectiveRailCollapsed && (
        <ResizeHandle
          ariaLabel="Resize navigation"
          onResizingChange={setResizing}
          onResize={(dx) => setRailWidth((w) => clamp(w + dx, RAIL_MIN, RAIL_MAX))}
        />
      )}
      <section className="flex min-w-0 flex-1 flex-col bg-background">
        <TopBar
          title={title}
          onOpenCommandCenter={() => setCommandCenterOpen(true)}
        />
        <div className="flex min-h-0 flex-1">
          <main
            className={cn(
              "flex h-full min-w-0 flex-col overflow-hidden border-r border-outline-variant bg-surface-container-lowest",
              inboxLayout ? "shrink-0" : "flex-1",
            )}
            style={inboxLayout ? { width: inboxListWidth } : undefined}
          >
            {children}
          </main>
          {inboxLayout && (
            <ResizeHandle
              ariaLabel="Resize inbox list"
              onResizingChange={setResizing}
              onResize={(dx) => setInboxListWidth((w) => clamp(w + dx, INBOX_LIST_MIN, INBOX_LIST_MAX))}
            />
          )}
          {showDetail && !narrow && !detailCollapsed && !inboxLayout && (
            <ResizeHandle
              ariaLabel="Resize detail panel"
              onResizingChange={setResizing}
              onResize={(dx) => setDetailWidth((w) => clamp(w - dx, DETAIL_MIN, DETAIL_MAX))}
            />
          )}
          {showDetail && (
            <aside
              style={
                !narrow && !detailCollapsed && !inboxLayout ? { width: detailWidth } : undefined
              }
              className={cn(
                "shrink-0 overflow-hidden bg-surface",
                narrow
                  ? cn(
                      "fixed inset-y-14 right-0 z-40 w-[min(480px,90vw)] border-l border-outline-variant shadow-raised transition-transform",
                      detailVisible ? "translate-x-0" : "translate-x-full",
                    )
                  : inboxLayout
                    ? "h-full min-w-0 flex-1 border-l border-outline-variant"
                    : cn(
                        "h-full border-l border-outline-variant",
                        !resizing && "transition-[width]",
                        detailCollapsed && "w-0 overflow-hidden",
                      ),
              )}
            >
              {!detailCollapsed && (
                <ItemDetailPane
                  documentId={selectedId}
                  mode={detailMode}
                  scrollToChunkId={scrollToChunkId}
                />
              )}
            </aside>
          )}
        </div>
      </section>
      <CommandPalette open={commandOpen} onOpenChange={setCommandOpen} />
      <CommandCenter open={commandCenterOpen} onOpenChange={setCommandCenterOpen} />
      <KeyboardHelp open={helpOpen} onOpenChange={setHelpOpen} />
    </div>
  );
}
