import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { EntityTypeIcon } from "@/components/shared/EntityTypeIcon";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useEntities } from "@/data/hooks";

export function EntitiesPage() {
  const [query, setQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const { data: entities = [], isLoading, isError } = useEntities(
    query || undefined,
    typeFilter || undefined,
  );

  return (
    <AppShell title="Entities" detailMode="library" showDetail={false} layout="standard">
      <div className="flex gap-2 border-b border-border px-3 py-2">
        <Input
          placeholder="Search entities…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="max-w-xs"
        />
        <Input
          placeholder="Type filter"
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="max-w-[140px]"
        />
      </div>

      {isLoading && (
        <div className="space-y-2 p-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      )}

      {isError && (
        <div className="p-4 text-status-failed text-body">Failed to load entities</div>
      )}

      {!isLoading && !isError && entities.length === 0 && (
        <div className="flex flex-1 items-center justify-center p-8 text-body text-muted-foreground">
          No entities found
        </div>
      )}

      {!isLoading && !isError && entities.length > 0 && (
        <div className="overflow-auto">
          <div className="grid grid-cols-[minmax(0,170px)_minmax(0,1fr)_auto] items-center gap-3 border-b border-border px-3 py-1.5 font-label text-micro font-bold uppercase tracking-wider text-muted-foreground">
            <span>Type</span>
            <span>Name</span>
            <span className="text-right">Docs</span>
          </div>
          <ul>
            {entities.map((entity) => (
              <li key={entity.entity_id}>
                <Link
                  to="/entities/$entityId"
                  params={{ entityId: String(entity.entity_id) }}
                  className="grid grid-cols-[minmax(0,170px)_minmax(0,1fr)_auto] items-center gap-3 border-b border-border px-3 py-2 hover:bg-muted/40"
                >
                  <EntityTypeIcon entityType={entity.entity_type} />
                  <span className="truncate font-label text-body-sm font-medium text-on-surface">
                    {entity.name}
                  </span>
                  <span className="font-label text-caption text-muted-foreground tabular-nums">
                    {entity.document_count}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </AppShell>
  );
}
