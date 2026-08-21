import { useEffect, useState, type ReactNode } from "react";
import { CommandCenter } from "./CommandCenter";
import { CommandPalette } from "./CommandPalette";
import { KeyboardHelp } from "./KeyboardHelp";
import { LeftRail } from "./LeftRail";
import { ResizeHandle } from "./ResizeHandle";
import { TopBar } from "./TopBar";
import { ItemDetailPane, type DetailMode } from "@/components/detail/ItemDetailPane";
import { useArchiveInboxItem, useDocument, useInbox, useReprocessDocument } from "@/data/hooks";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";
import { KEYBOARD_SHORTCUTS, matchesShortcut } from "@/lib/keyboardShortcuts";
import { cn } from "@/lib/utils";

const clamp = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value));

interface AppShellProps {
  title: string;
  children: ReactNode | ((controls: { openCommandCenter: () => void }) => ReactNode);
  detailMode: DetailMode;
  showDetail?: boolean;
}

const RAIL_KEY = "hermione-rail-collapsed";
const DETAIL_KEY = "hermione-detail-collapsed";
const RAIL_WIDTH_KEY = "hermione-rail-width";
const DETAIL_WIDTH_KEY = "hermione-detail-width";
const RAIL_MIN = 200;
const RAIL_MAX = 420;
const RAIL_DEFAULT = 260;
const DETAIL_MIN = 320;
const DETAIL_MAX = 720;
const DETAIL_DEFAULT = 480;

const readStoredWidth = (key: string, min: number, max: number, fallback: number) => {
  const stored = Number(localStorage.getItem(key));
  return stored >= min && stored <= max ? stored : fallback;
};

export function AppShell({
  title,
  children,
  detailMode,
  showDetail = true,
}: AppShellProps) {
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const { data: selectedDocument } = useDocument(selectedId);
  const { data: inbox } = useInbox("all");
  const archiveSelected = useArchiveInboxItem();
  const reprocessSelected = useReprocessDocument();
  const [railCollapsed, setRailCollapsed] = useState(
    () => localStorage.getItem(RAIL_KEY) === "true",
  );
  const [detailCollapsed] = useState(
    () => localStorage.getItem(DETAIL_KEY) === "true",
  );
  const [commandOpen, setCommandOpen] = useState(false);
  const [commandCenterOpen, setCommandCenterOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [veryNarrow, setVeryNarrow] = useState(window.innerWidth < 820);
  const [railWidth, setRailWidth] = useState(() =>
    readStoredWidth(RAIL_WIDTH_KEY, RAIL_MIN, RAIL_MAX, RAIL_DEFAULT),
  );
  const [detailWidth, setDetailWidth] = useState(() =>
    readStoredWidth(DETAIL_WIDTH_KEY, DETAIL_MIN, DETAIL_MAX, DETAIL_DEFAULT),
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
    const onResize = () => setVeryNarrow(window.innerWidth < 820);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      const isTextField =
        target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.isContentEditable;

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.commandPalette)) {
        if (isTextField && e.key === "/") return;
        e.preventDefault();
        setCommandOpen(true);
        return;
      }

      if (!isTextField && matchesShortcut(e, KEYBOARD_SHORTCUTS.help)) {
        e.preventDefault();
        setHelpOpen(true);
        return;
      }

      if (matchesShortcut(e, KEYBOARD_SHORTCUTS.dismiss)) {
        setCommandOpen(false);
        setHelpOpen(false);
        if (selectedId) setSelected(null);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [selectedId, setSelected]);

  const effectiveRailCollapsed = veryNarrow || railCollapsed;
  const narrowDetailTakeover = Boolean(veryNarrow && showDetail && !detailCollapsed && selectedId);
  const showDetailPane = Boolean(
    showDetail && !detailCollapsed && (!veryNarrow || selectedId),
  );
  const openCommandCenter = () => setCommandCenterOpen(true);
  const content =
    typeof children === "function" ? children({ openCommandCenter }) : children;
  const canArchiveSelected = Boolean(
    selectedId && inbox?.items.some((item) => item.document.id === selectedId),
  );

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
        resizing={resizing || veryNarrow}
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
          onOpenCommandCenter={openCommandCenter}
        />
        <div className="flex min-h-0 flex-1">
          <main
            className={cn(
              "flex h-full min-w-0 flex-1 flex-col overflow-hidden border-r border-outline-variant bg-surface-container-lowest",
              narrowDetailTakeover && "hidden",
            )}
          >
            {content}
          </main>
          {showDetailPane && !veryNarrow && (
            <ResizeHandle
              ariaLabel="Resize detail panel"
              onResizingChange={setResizing}
              onResize={(dx) => setDetailWidth((w) => clamp(w - dx, DETAIL_MIN, DETAIL_MAX))}
            />
          )}
          {showDetailPane && (
            <aside
              style={veryNarrow ? undefined : { width: detailWidth }}
              className={cn(
                "h-full min-w-0 overflow-hidden border-l border-outline-variant bg-surface",
                veryNarrow ? "w-0 flex-1" : "shrink-0",
                !resizing && !veryNarrow && "transition-[width]",
              )}
            >
              <ItemDetailPane
                documentId={selectedId}
                mode={detailMode}
                onClose={veryNarrow ? () => setSelected(null) : undefined}
              />
            </aside>
          )}
        </div>
      </section>
      <CommandPalette
        open={commandOpen}
        onOpenChange={setCommandOpen}
        selectedDocument={selectedDocument ?? null}
        canArchiveSelected={canArchiveSelected}
        archivePending={archiveSelected.isPending}
        onArchiveSelected={() => {
          if (!selectedId || !canArchiveSelected) return;
          archiveSelected.mutate(selectedId, { onSuccess: () => setSelected(null) });
        }}
        onReprocessSelected={() => {
          if (selectedDocument?.status === "failed") reprocessSelected.mutate(selectedDocument.id);
        }}
      />
      <CommandCenter open={commandCenterOpen} onOpenChange={setCommandCenterOpen} />
      <KeyboardHelp open={helpOpen} onOpenChange={setHelpOpen} />
    </div>
  );
}
