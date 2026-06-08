import { useEffect, useState, type ReactNode } from "react";
import { CommandPalette } from "./CommandPalette";
import { KeyboardHelp } from "./KeyboardHelp";
import { LeftRail } from "./LeftRail";
import { TopBar } from "./TopBar";
import { ItemDetailPane, type DetailMode } from "@/components/detail/ItemDetailPane";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";
import { cn } from "@/lib/utils";

interface AppShellProps {
  title: string;
  children: ReactNode;
  detailMode: DetailMode;
  isQuarantine?: boolean;
  scrollToChunkId?: number | null;
  showDetail?: boolean;
}

const RAIL_KEY = "hermione-rail-collapsed";
const DETAIL_KEY = "hermione-detail-collapsed";

export function AppShell({
  title,
  children,
  detailMode,
  isQuarantine,
  scrollToChunkId,
  showDetail = true,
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
  const [helpOpen, setHelpOpen] = useState(false);
  const [narrow, setNarrow] = useState(window.innerWidth < 1100);
  const [veryNarrow, setVeryNarrow] = useState(window.innerWidth < 820);

  useEffect(() => {
    localStorage.setItem(RAIL_KEY, String(railCollapsed));
  }, [railCollapsed]);

  useEffect(() => {
    localStorage.setItem(DETAIL_KEY, String(detailCollapsed));
  }, [detailCollapsed]);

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

  return (
    <div className="relative flex h-screen flex-col overflow-hidden">
      <div className="paper-texture pointer-events-none fixed inset-0 dark:block hidden" aria-hidden />
      <TopBar title={title} onOpenCommand={() => setCommandOpen(true)} />
      <div className="flex min-h-0 flex-1">
        <LeftRail
          collapsed={effectiveRailCollapsed}
          onToggleCollapse={() => setRailCollapsed((c) => !c)}
        />
        <main className="flex min-w-[360px] flex-1 flex-col border-r border-outline-variant bg-background">
          {children}
        </main>
        {showDetail && (
          <aside
            className={cn(
              "shrink-0 bg-surface",
              narrow
                ? cn(
                    "fixed inset-y-14 right-0 z-40 w-[min(480px,90vw)] border-l border-outline-variant shadow-raised transition-transform",
                    detailVisible ? "translate-x-0" : "translate-x-full",
                  )
                : cn(
                    "border-l border-outline-variant transition-[width]",
                    detailCollapsed ? "w-0 overflow-hidden" : "w-[min(480px,40vw)]",
                  ),
            )}
          >
            {!detailCollapsed && (
              <ItemDetailPane
                documentId={selectedId}
                mode={detailMode}
                isQuarantine={isQuarantine}
                scrollToChunkId={scrollToChunkId}
              />
            )}
          </aside>
        )}
      </div>
      <CommandPalette open={commandOpen} onOpenChange={setCommandOpen} />
      <KeyboardHelp open={helpOpen} onOpenChange={setHelpOpen} />
    </div>
  );
}
