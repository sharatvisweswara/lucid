import { Link, useParams } from "@tanstack/react-router";
import { AppShell } from "@/components/shell/AppShell";
import { ItemDetailPane } from "@/components/detail/ItemDetailPane";
import { Skeleton } from "@/components/ui/skeleton";
import { useEntity } from "@/data/hooks";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

export function EntityDetailPage() {
  const { entityId } = useParams({ strict: false }) as { entityId: string };
  const id = Number(entityId);
  const { data, isLoading, isError } = useEntity(Number.isFinite(id) ? id : null);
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

  const { entity, documents, connected_entities } = data;

  return (
    <AppShell title={entity.name} detailMode="library" layout="standard">
      <div className="overflow-auto p-4">
        <p className="text-small text-muted-foreground">{entity.entity_type}</p>
        {entity.description && (
          <p className="mt-2 text-body">{entity.description}</p>
        )}

        <section className="mt-6">
          <h3 className="mb-2 text-small font-medium text-muted-foreground">
            Mentions ({documents.length})
          </h3>
          <ul className="space-y-1">
            {documents.map((doc) => (
              <li key={doc.document_id}>
                <button
                  type="button"
                  className="w-full rounded-md border border-border px-3 py-2 text-left hover:bg-muted/50"
                  onClick={() => setSelected(doc.document_id)}
                >
                  <p className="text-body-dense font-medium">{doc.title}</p>
                  <p className="text-micro text-muted-foreground">
                    {doc.mention_count} mention{doc.mention_count !== 1 ? "s" : ""}
                  </p>
                </button>
              </li>
            ))}
          </ul>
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
