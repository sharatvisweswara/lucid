import { Command } from "cmdk";
import { useNavigate, useSearch } from "@tanstack/react-router";
import {
  BookOpen,
  Inbox,
  MessageCircleQuestion,
  Network,
  Search,
  Settings,
} from "lucide-react";
import { Dialog, DialogContent } from "@/components/ui/dialog";

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const NAV_ITEMS = [
  { label: "Inbox", to: "/", icon: Inbox },
  { label: "Ask", to: "/ask", icon: MessageCircleQuestion },
  { label: "Library", to: "/library", icon: BookOpen },
  { label: "Graph", to: "/graph", icon: Network },
  { label: "Settings", to: "/settings", icon: Settings },
] as const;

export function CommandPalette({ open, onOpenChange }: CommandPaletteProps) {
  const navigate = useNavigate();
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;

  const run = (fn: () => void) => {
    onOpenChange(false);
    fn();
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl p-0">
        <Command className="[&_[cmdk-group-heading]]:px-4 [&_[cmdk-group-heading]]:font-label [&_[cmdk-group-heading]]:text-micro [&_[cmdk-group-heading]]:font-bold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.2em] [&_[cmdk-group-heading]]:text-outline">
          <div className="flex items-center gap-4 border-b border-outline-variant p-6">
            <Search className="h-5 w-5 shrink-0 text-secondary" />
            <Command.Input
              placeholder="Search knowledge or ask…"
              className="flex-1 bg-transparent font-display text-xl text-on-surface outline-none placeholder:text-outline"
            />
            <span className="rounded-lg border border-outline-variant bg-surface-container px-3 py-1 font-label text-micro font-bold text-outline">
              ESC
            </span>
          </div>
          <Command.List className="max-h-80 overflow-auto p-4">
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
                  <item.icon className="h-4 w-4 text-secondary" />
                  {item.label}
                </Command.Item>
              ))}
            </Command.Group>
            <Command.Group heading="Actions">
              <Command.Item
                value="search-action"
                onSelect={() =>
                  run(() =>
                    void navigate({
                      to: "/ask",
                      search: { ...search, mode: "results" },
                    }),
                  )
                }
                className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
              >
                <Search className="h-4 w-4 text-secondary" />
                Search corpus…
              </Command.Item>
              <Command.Item
                value="ask-action"
                onSelect={() =>
                  run(() =>
                    void navigate({
                      to: "/ask",
                      search: { ...search, mode: "answer" },
                    }),
                  )
                }
                className="flex cursor-pointer items-center gap-4 rounded-xl p-4 font-label font-bold text-on-surface aria-selected:bg-surface-container"
              >
                <MessageCircleQuestion className="h-4 w-4 text-secondary" />
                Ask a question…
              </Command.Item>
            </Command.Group>
          </Command.List>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
