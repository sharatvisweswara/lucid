import { Link, useParams } from "@tanstack/react-router";
import { AppShell } from "@/components/shell/AppShell";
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

  const connectedGroups = data?.connected_entities ?? [];

  if (isLoading) {
    return (
      <AppShell title="Entity" detailMode="library">
        <div className="space-y-2 p-4">
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-24 w-full" />
        </div>
      </AppShell>
    );
  }

  if (isError || !data) {
    return (
      <AppShell title="Entity" detailMode="library" showDetail={false}>
        <div className="p-4 text-status-failed">Entity not found</div>
      </AppShell>
    );
  }

  const { entity } = data;
  const mentions = mentionsData?.items ?? [];

  return (
    <AppShell title={entity.name} detailMode="library">
      <div className="overflow-auto p-4">
        <p className="text-small text-muted-foreground">{entity.entity_type}</p>
        {entity.description && (
          <p className="mt-2 text-body">{entity.description}</p>
        )}
        <Link
          to="/intelligence"
          search={{ mode: "ask", entity: String(entity.entity_id), entity_name: entity.name }}
          className="mt-4 inline-flex items-center rounded-md border border-outline-variant px-3 py-2 font-label text-body-sm font-bold text-primary hover:bg-primary/5"
        >
          Ask about this entity
        </Link>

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
          {connectedGroups.length === 0 ? (
            <p className="text-body text-muted-foreground">No connected entities</p>
          ) : (
            <div className="space-y-4">
              {connectedGroups.map((group) => {
                const overflow = group.total_count - group.entities.length;
                return (
                  <div key={group.entity_type}>
                    <p className="mb-2 font-label text-micro font-bold uppercase tracking-wider text-outline">
                      {group.entity_type}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {group.entities.map((ce) => (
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
        </section>
      </div>
    </AppShell>
  );
}
