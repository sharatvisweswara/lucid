import { AlertTriangle, Command, Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useStreams } from "@/data/hooks";
import { useTheme } from "@/hooks/useTheme";

interface TopBarProps {
  title: string;
  onOpenCommand: () => void;
}

export function TopBar({ title, onOpenCommand }: TopBarProps) {
  const { data: streams = [] } = useStreams();
  const failing = streams.filter((s) => s.consecutive_failures > 0);
  const { theme, toggle } = useTheme();

  return (
    <header className="sticky top-0 z-50 flex h-14 shrink-0 items-center justify-between border-b border-outline-variant bg-surface px-gutter">
      <h1 className="truncate font-display text-xl font-bold tracking-tight text-primary">
        {title}
      </h1>
      <div className="flex items-center gap-2">
        {failing.length > 0 && (
          <span
            className="flex items-center gap-1 rounded-full border border-error/20 bg-error-container px-2 py-0.5 font-label text-micro font-bold text-status-failed"
            title={failing.map((s) => s.title ?? s.url).join(", ")}
          >
            <AlertTriangle className="h-3 w-3" aria-hidden />
            {failing.length} stream{failing.length > 1 ? "s" : ""} failing
          </span>
        )}
        <Button variant="ghost" size="icon" onClick={toggle} aria-label="Toggle theme">
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>
        <Button
          variant="outline"
          size="sm"
          className="hidden gap-1.5 rounded-full sm:inline-flex"
          onClick={onOpenCommand}
        >
          <Command className="h-3.5 w-3.5" />
          <span className="font-label text-micro font-bold text-outline">⌘K</span>
        </Button>
      </div>
    </header>
  );
}
