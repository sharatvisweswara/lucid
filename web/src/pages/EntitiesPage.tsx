import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { AppShell } from "@/components/shell/AppShell";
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
    <AppShell title="Entities" detailMode="library" showDetail={false}>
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
            <Skeleton key={i} className="h-12 w-full" />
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
        <ul className="overflow-auto">
          {entities.map((entity) => (
            <li key={entity.entity_id}>
              <Link
                to="/entities/$entityId"
                params={{ entityId: String(entity.entity_id) }}
                className="flex items-center justify-between border-b border-border px-3 py-3 hover:bg-muted/40"
              >
                <div>
                  <p className="text-body-dense font-medium">{entity.name}</p>
                  <p className="text-small text-muted-foreground">{entity.entity_type}</p>
                </div>
                <span className="text-micro text-muted-foreground">
                  {entity.document_count} docs
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </AppShell>
  );
}
