import { Link, useParams } from "@tanstack/react-router";
import { useMemo } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { ItemDetailPane } from "@/components/detail/ItemDetailPane";
import { DocumentRow } from "@/components/shared/DocumentRow";
import { Skeleton } from "@/components/ui/skeleton";
import { useEntity, useLibrary } from "@/data/hooks";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

export function EntityDetailPage() {
  const { entityId } = useParams({ strict: false }) as { entityId: string };
  const id = Number(entityId);
  const { data, isLoading, isError } = useEntity(Number.isFinite(id) ? id : null);
  const { data: mentionsData } = useLibrary(
    { entity: Number.isFinite(id) ? String(id) : undefined },
    { enabled: Number.isFinite(id) },
  );
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();

  const connectedByType = useMemo(() => {
    const list = data?.connected_entities ?? [];
    const groups = new Map<string, typeof list>();
    for (const ce of list) {
      const group = groups.get(ce.entity_type) ?? [];
      group.push(ce);
      groups.set(ce.entity_type, group);
    }
    return Array.from(groups.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [data?.connected_entities]);

  if (isLoading) {
    return (
      <AppShell title="Entity" detailMode="library" layout="standard">
        <div className="space-y-2 p-4">
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-24 w-full" />
        </div>
      </AppShell>
    );
  }

  if (isError || !data) {
    return (
      <AppShell title="Entity" detailMode="library" showDetail={false} layout="standard">
        <div className="p-4 text-status-failed">Entity not found</div>
      </AppShell>
    );
  }

  const { entity, connected_entities } = data;
  const mentions = mentionsData?.items ?? [];

  return (
    <AppShell title={entity.name} detailMode="library" layout="standard">
      <div className="overflow-auto p-4">
        <p className="text-small text-muted-foreground">{entity.entity_type}</p>
        {entity.description && (
          <p className="mt-2 text-body">{entity.description}</p>
        )}

        <section className="mt-6">
          <h3 className="mb-2 text-small font-medium text-muted-foreground">
            Mentions ({mentions.length})
          </h3>
          <div className="rounded-md border border-outline-variant overflow-hidden">
            {mentions.map((doc) => (
              <DocumentRow
                key={doc.id}
                document={doc}
                selected={doc.id === selectedId}
                onClick={() => setSelected(doc.id)}
              />
            ))}
            {mentions.length === 0 && (
              <p className="px-4 py-3 text-body text-muted-foreground">No documents found</p>
            )}
          </div>
        </section>

        <section className="mt-6">
          <h3 className="mb-2 text-small font-medium text-muted-foreground">
            Connected entities
          </h3>
          {connectedByType.length === 0 ? (
            <p className="text-body text-muted-foreground">No connected entities</p>
          ) : (
            <div className="space-y-4">
              {connectedByType.map(([type, entities]) => (
                <div key={type}>
                  <p className="mb-2 font-label text-micro font-bold uppercase tracking-wider text-outline">
                    {type}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {entities.map((ce) => (
                      <Link
                        key={ce.entity_id}
                        to="/entities/$entityId"
                        params={{ entityId: String(ce.entity_id) }}
                        className="rounded-full border border-transparent bg-surface-container-high px-4 py-1.5 font-label text-caption font-bold text-on-surface transition-all hover:border-secondary"
                      >
                        {ce.name}
                        <span className="ml-1.5 font-normal text-outline">
                          {ce.shared_document_count}
                        </span>
                      </Link>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
      {selectedId && (
        <aside className="hidden" aria-hidden>
          <ItemDetailPane documentId={selectedId} mode="library" />
        </aside>
      )}
    </AppShell>
  );
}
