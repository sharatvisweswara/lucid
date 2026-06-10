import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useEntities } from "@/data/hooks";

export function EntitiesPage() {
  const [query, setQuery] = useState("");
  const { data: groups = [], isLoading, isError } = useEntities(query || undefined);

  const totalEntities = groups.reduce((sum, g) => sum + g.total_count, 0);

  return (
    <AppShell title="Entities" detailMode="library" showDetail={false} layout="standard">
      <div className="border-b border-border px-3 py-2">
        <Input
          placeholder="Search entities…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="max-w-xs"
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

      {!isLoading && !isError && totalEntities === 0 && (
        <div className="flex flex-1 items-center justify-center p-8 text-body text-muted-foreground">
          No entities found
        </div>
      )}

      {!isLoading && !isError && totalEntities > 0 && (
        <div className="overflow-auto p-4 space-y-6">
          {groups.map((group) => {
            const overflow = group.total_count - group.entities.length;
            return (
              <div key={group.entity_type}>
                <p className="mb-2 font-label text-micro font-bold uppercase tracking-wider text-outline">
                  {group.entity_type}
                </p>
                <div className="flex flex-wrap gap-2">
                  {group.entities.map((entity) => (
                    <Link
                      key={entity.entity_id}
                      to="/entities/$entityId"
                      params={{ entityId: String(entity.entity_id) }}
                      className="rounded-full border border-transparent bg-surface-container-high px-4 py-1.5 font-label text-caption font-bold text-on-surface transition-all hover:border-secondary"
                    >
                      {entity.name}
                      <span className="ml-1.5 font-normal text-outline">
                        {entity.document_count}
                      </span>
                    </Link>
                  ))}
                </div>
                {overflow > 0 && (
                  <p className="mt-2 text-caption text-muted-foreground">
                    + {overflow} more
                  </p>
                )}
              </div>
            );
          })}
        </div>
      )}
    </AppShell>
  );
}
