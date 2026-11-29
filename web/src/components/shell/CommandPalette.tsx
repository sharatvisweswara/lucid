import { Command } from "cmdk";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Icon } from "@/components/ui/icon";

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  selectedDocument: { id: string; title: string; status: string } | null;
  canArchiveSelected: boolean;
  archivePending: boolean;
  onArchiveSelected: () => void;
  onReprocessSelected: () => void;
}

const NAV_ITEMS = [
  { label: "Inbox", to: "/", icon: "inbox" },
  { label: "Intelligence", to: "/intelligence", icon: "auto_awesome" },
  { label: "Library", to: "/library", icon: "local_library" },
  { label: "Graph", to: "/graph", icon: "hub" },
  { label: "Activity", to: "/activity", icon: "monitoring" },
  { label: "Settings", to: "/settings", icon: "settings" },
] as const;

export function CommandPalette({
  open,
  onOpenChange,
  selectedDocument,
  canArchiveSelected,
  archivePending,
  onArchiveSelected,
  onReprocessSelected,
}: CommandPaletteProps) {
  const navigate = useNavigate();
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;

  const run = (fn: () => void) => {
    onOpenChange(false);
    fn();
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="top-[100px] max-w-2xl -translate-y-0 p-0 [&>button]:hidden">
        <Command className="[&_div[cmdk-group-heading]]:px-4 [&_div[cmdk-group-heading]]:font-label [&_div[cmdk-group-heading]]:text-micro [&_div[cmdk-group-heading]]:font-bold [&_div[cmdk-group-heading]]:uppercase [&_div[cmdk-group-heading]]:tracking-[0.2em] [&_div[cmdk-group-heading]]:text-outline">
          <div className="flex items-center gap-4 border-b border-outline-variant p-6">
            <Icon name="search" className="text-xl shrink-0 text-secondary" />
            <Command.Input
              placeholder="Search knowledge or ask…"
              className="flex-1 bg-transparent font-display text-xl text-on-surface outline-none placeholder:text-outline"
            />
            <span className="rounded-lg border border-outline-variant bg-surface-container px-3 py-1 font-label text-micro font-bold text-outline">
              ESC
            </span>
          </div>
          <Command.List className="max-h-list overflow-auto p-4">
            <Command.Empty className="py-6 text-center font-label text-body-sm text-on-surface-variant">
              No results
            </Command.Empty>
            <Command.Group heading="Navigate">
              {NAV_ITEMS.map((item) => (
                <Command.Item
                  key={item.to}
                  value={item.label}
                  onSelect={() => run(() => void navigate({ to: item.to }))}
                  className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
                >
                  <Icon name={item.icon} className="text-base text-secondary" />
                  {item.label}
                </Command.Item>
              ))}
            </Command.Group>
            <Command.Group heading="Actions">
              {(["Open schedules", "New schedule"] as const).map((label) => <Command.Item key={label} value={label}
                onSelect={() => run(() => void navigate({ to: "/settings", search: { tab: "schedules", ...(label === "New schedule" && { scheduleView: "new" }) } }))}
                className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container">
                <Icon name="schedule" className="text-base text-secondary" />{label}
              </Command.Item>)}
              {canArchiveSelected && (
                <Command.Item
                  value="archive-selected"
                  disabled={archivePending}
                  onSelect={() => run(onArchiveSelected)}
                  className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container data-[disabled]:cursor-not-allowed data-[disabled]:opacity-50"
                >
                  <Icon name="archive" className="text-base text-secondary" />
                  {archivePending ? "Archiving selected…" : "Archive selected"}
                </Command.Item>
              )}
              {selectedDocument?.status === "failed" && (
                <Command.Item
                  value="reprocess-selected"
                  onSelect={() => run(onReprocessSelected)}
                  className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
                >
                  <Icon name="refresh" className="text-base text-secondary" />
                  Reprocess selected
                </Command.Item>
              )}
              {selectedDocument && (
                <Command.Item
                  value="ask-about-selected"
                  onSelect={() =>
                    run(() =>
                      void navigate({
                        to: "/intelligence",
                        search: {
                          ...search,
                          mode: "ask",
                          q: `What should I know about “${selectedDocument.title}”?`,
                          selected: selectedDocument.id,
                        },
                      }),
                    )
                  }
                  className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
                >
                  <Icon name="chat_bubble" className="text-base text-secondary" />
                  Ask about selected content
                </Command.Item>
              )}
              <Command.Item
                value="open-theme-settings"
                onSelect={() =>
                  run(() =>
                    void navigate({ to: "/settings", search: { ...search, tab: "appearance" } }),
                  )
                }
                className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
              >
                <Icon name="palette" className="text-base text-secondary" />
                Open theme settings
              </Command.Item>
              <Command.Item
                value="search-action"
                onSelect={() =>
                  run(() =>
                    void navigate({
                      to: "/intelligence",
                      search: { ...search, mode: "search" },
                    }),
                  )
                }
                className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
              >
                <Icon name="search" className="text-base text-secondary" />
                Search corpus…
              </Command.Item>
              <Command.Item
                value="ask-action"
                onSelect={() =>
                  run(() =>
                    void navigate({
                      to: "/intelligence",
                      search: { ...search, mode: "ask" },
                    }),
                  )
                }
                className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
              >
                <Icon name="chat_bubble" className="text-base text-secondary" />
                Ask a question…
              </Command.Item>
              <Command.Item
                value="chat-action"
                onSelect={() =>
                  run(() =>
                    void navigate({
                      to: "/intelligence",
                      search: { ...search, mode: "chat" },
                    }),
                  )
                }
                className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
              >
                <Icon name="forum" className="text-base text-secondary" />
                Chat with corpus…
              </Command.Item>
            </Command.Group>
          </Command.List>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
