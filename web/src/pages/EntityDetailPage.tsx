import { Link, useParams } from "@tanstack/react-router";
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
          {connected_entities.length === 0 ? (
            <p className="text-body text-muted-foreground">No connected entities</p>
          ) : (
            <ul className="space-y-1">
              {connected_entities.map((ce) => (
                <li key={ce.entity_id}>
                  <Link
                    to="/entities/$entityId"
                    params={{ entityId: String(ce.entity_id) }}
                    className="flex justify-between rounded-md border border-border px-3 py-2 hover:bg-muted/50"
                  >
                    <span className="text-body-dense">{ce.name}</span>
                    <span className="text-micro text-muted-foreground">
                      {ce.shared_document_count} shared
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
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
