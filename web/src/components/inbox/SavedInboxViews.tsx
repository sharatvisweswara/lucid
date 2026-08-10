import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import {
  inboxViewFiltersEqual,
  type SavedInboxView,
  type SavedInboxViewFilters,
  type SavedInboxViewMutation,
} from "./savedViews";

interface SavedInboxViewsProps {
  views: SavedInboxView[];
  activeFilters: SavedInboxViewFilters;
  availableStreamIds: ReadonlySet<string>;
  collapsed: boolean;
  onRestore: (filters: SavedInboxViewFilters) => void;
  onRename: (id: string, name: string) => SavedInboxViewMutation;
  onDelete: (id: string) => boolean;
}

function safeFilters(filters: SavedInboxViewFilters, availableStreamIds: ReadonlySet<string>): SavedInboxViewFilters {
  if (!filters.stream || availableStreamIds.has(filters.stream)) return filters;
  const withoutStream = { ...filters };
  delete withoutStream.stream;
  return withoutStream;
}

function SavedViewRow({
  view,
  active,
  collapsed,
  availableStreamIds,
  onRestore,
  onRename,
  onDelete,
}: {
  view: SavedInboxView;
  active: boolean;
  collapsed: boolean;
  availableStreamIds: ReadonlySet<string>;
  onRestore: (filters: SavedInboxViewFilters) => void;
  onRename: (id: string, name: string) => SavedInboxViewMutation;
  onDelete: (id: string) => boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(view.name);
  const [error, setError] = useState<string | null>(null);

  if (collapsed) {
    return (
      <li>
        <button
          type="button"
          className={cn(
            "flex w-full justify-center rounded-lg px-2 py-2 text-primary transition-colors hover:bg-surface-container-high",
            active && "bg-surface-container-lowest shadow-sm",
          )}
          onClick={() => onRestore(safeFilters(view.filters, availableStreamIds))}
          aria-label={`Saved view: ${view.name}`}
          aria-current={active ? "page" : undefined}
          title={view.name}
        >
          <Icon name="bookmark" fill={active} className="text-xl" />
        </button>
      </li>
    );
  }

  const submitRename = () => {
    const result = onRename(view.id, name);
    if (result.ok) {
      setEditing(false);
      setError(null);
    } else {
      setError(result.error);
    }
  };

  return (
    <li className="group">
      {editing ? (
        <div className="space-y-1 rounded-lg bg-surface-container px-2 py-2">
          <Input
            value={name}
            onChange={(event) => setName(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") submitRename();
              if (event.key === "Escape") {
                setName(view.name);
                setEditing(false);
                setError(null);
              }
            }}
            aria-label={`Rename saved view ${view.name}`}
            autoFocus
          />
          {error && <p className="px-1 text-caption text-status-failed" role="alert">{error}</p>}
          <div className="flex justify-end gap-1">
            <Button type="button" variant="ghost" size="sm" onClick={() => { setEditing(false); setName(view.name); setError(null); }}>
              Cancel
            </Button>
            <Button type="button" size="sm" onClick={submitRename}>Save</Button>
          </div>
        </div>
      ) : (
        <div className={cn("flex items-center gap-1 rounded-lg", active && "bg-surface-container-lowest shadow-sm")}>
          <button
            type="button"
            className="flex min-w-0 flex-1 items-center gap-2 rounded-lg px-2 py-2 text-left font-label text-body-sm text-on-surface-variant hover:text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/30"
            onClick={() => onRestore(safeFilters(view.filters, availableStreamIds))}
            aria-current={active ? "page" : undefined}
          >
            <Icon name="bookmark" fill={active} className="shrink-0 text-base text-primary" />
            <span className="truncate">{view.name}</span>
          </button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7 shrink-0 opacity-60 group-hover:opacity-100"
            onClick={() => { setEditing(true); setError(null); }}
            aria-label={`Rename saved view ${view.name}`}
          >
            <Icon name="edit" className="text-sm" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7 shrink-0 opacity-60 group-hover:opacity-100"
            onClick={() => onDelete(view.id)}
            aria-label={`Delete saved view ${view.name}`}
          >
            <Icon name="delete" className="text-sm" />
          </Button>
        </div>
      )}
    </li>
  );
}

export function SavedInboxViews({
  views,
  activeFilters,
  availableStreamIds,
  collapsed,
  onRestore,
  onRename,
  onDelete,
}: SavedInboxViewsProps) {
  if (views.length === 0) return null;

  return (
    <div className={cn("mt-8", collapsed ? "px-2" : "px-4")}>
      {!collapsed && (
        <p className="mb-3 px-1 font-label text-micro font-bold uppercase tracking-widest text-outline">
          Saved views
        </p>
      )}
      <ul className={cn("space-y-1", collapsed && "space-y-2")}>
        {views.map((view) => (
          <SavedViewRow
            key={view.id}
            view={view}
            active={inboxViewFiltersEqual(activeFilters, view.filters)}
            collapsed={collapsed}
            availableStreamIds={availableStreamIds}
            onRestore={onRestore}
            onRename={onRename}
            onDelete={onDelete}
          />
        ))}
      </ul>
    </div>
  );
}
