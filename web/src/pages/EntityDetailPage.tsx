import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { DocumentRow } from "@/components/shared/DocumentRow";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  entityCurationErrorMessage,
  useAddEntityAlias,
  useEntities,
  useEntity,
  useLibrary,
  useMergeEntities,
  useRemoveEntityAlias,
} from "@/data/hooks";
import type { EntityAlias, EntityDetail, EntityResult } from "@/data/types";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

function entityNameKey(name: string): string {
  // JavaScript has no casefold primitive. Keep client-side validation aligned
  // with the mock's locale-independent approximation of Python casefold().
  return name
    .normalize("NFKC")
    .trim()
    .replace(/\s+/gu, " ")
    .toLowerCase()
    .replace(/ß/gu, "ss")
    .replace(/ς/gu, "σ")
    .replace(/ſ/gu, "s");
}

function entityTypeLabel(entityType: string): string {
  return entityType.charAt(0).toLocaleUpperCase() + entityType.slice(1);
}

function documentCountLabel(count: number): string {
  return `${count} ${count === 1 ? "document" : "documents"}`;
}

function newMergeKey(sourceId: number, targetId: number): string {
  const randomPart = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;
  return `entity-merge-${sourceId}-${targetId}-${randomPart}`;
}

export function EntityDetailPage() {
  const { entityId } = useParams({ strict: false }) as { entityId: string };
  const navigate = useNavigate();
  const requestedId = Number(entityId);
  const validRequestedId = Number.isFinite(requestedId) ? requestedId : null;
  const { data, isLoading, isError } = useEntity(validRequestedId);
  const canonicalId = data?.entity.entity_id ?? null;
  const { data: mentionsData } = useLibrary(
    { entity: canonicalId === null ? undefined : String(canonicalId) },
    { enabled: canonicalId !== null },
  );
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const replacedRouteRef = useRef<string | null>(null);
  const [resolutionNotice, setResolutionNotice] = useState<{
    canonicalEntityId: number;
    message: string;
  } | null>(null);
  const resolutionStatus = resolutionNotice?.canonicalEntityId === canonicalId
    ? resolutionNotice.message
    : null;

  const replaceCanonicalRoute = useCallback(
    (sourceEntityId: number, canonicalEntityId: number) => {
      const routeKey = `${sourceEntityId}:${canonicalEntityId}`;
      if (replacedRouteRef.current === routeKey) return Promise.resolve();
      replacedRouteRef.current = routeKey;
      return navigate({
        to: "/entities/$entityId",
        params: { entityId: String(canonicalEntityId) },
        replace: true,
      });
    },
    [navigate],
  );
  const navigateToCanonical = useCallback(
    (canonicalEntityId: number, statusMessage?: string) => {
      if (statusMessage) {
        setResolutionNotice({ canonicalEntityId, message: statusMessage });
      }
      return replaceCanonicalRoute(validRequestedId ?? canonicalEntityId, canonicalEntityId);
    },
    [replaceCanonicalRoute, validRequestedId],
  );

  useEffect(() => {
    if (!data || data.resolved_from_entity_id === null) return;
    const resolvedFromName = data.aliases.find(
      (alias) => alias.source_entity_id === data.resolved_from_entity_id,
    )?.name;
    const message = `${resolvedFromName ?? `Entity ${data.resolved_from_entity_id}`} was merged into ${data.entity.name}.`;
    let cancelled = false;
    void Promise.resolve(
      replaceCanonicalRoute(data.resolved_from_entity_id, data.entity.entity_id),
    ).then(() => {
      if (!cancelled) setResolutionNotice({ canonicalEntityId: data.entity.entity_id, message });
    });
    return () => {
      cancelled = true;
    };
  }, [data, replaceCanonicalRoute]);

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
        {resolutionStatus && (
          <p
            role="status"
            aria-live="polite"
            className="mb-4 rounded-md border border-outline-variant bg-surface-container px-4 py-3 text-body-sm text-on-surface"
          >
            {resolutionStatus}
          </p>
        )}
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

        <EntityManagement detail={data} onNavigateCanonical={navigateToCanonical} />

        <section className="mt-6">
          <h3 className="mb-2 text-small font-medium text-muted-foreground">
            Mentions ({mentions.length})
          </h3>
          <div className="overflow-hidden rounded-md border border-outline-variant">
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
                      {group.entities.map((connectedEntity) => (
                        <Link
                          key={connectedEntity.entity_id}
                          to="/entities/$entityId"
                          params={{ entityId: String(connectedEntity.entity_id) }}
                          className="rounded-full border border-transparent bg-surface-container-high px-4 py-1.5 font-label text-caption font-bold text-on-surface transition-all hover:border-secondary"
                        >
                          {connectedEntity.name}
                          <span className="ml-1.5 font-normal text-outline">
                            {connectedEntity.shared_document_count}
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

function EntityManagement({
  detail,
  onNavigateCanonical,
}: {
  detail: EntityDetail;
  onNavigateCanonical: (entityId: number, statusMessage?: string) => void;
}) {
  const { entity, aliases } = detail;
  const addAlias = useAddEntityAlias();
  const [aliasName, setAliasName] = useState("");
  const [aliasStatus, setAliasStatus] = useState<string | null>(null);
  const addingAliasRef = useRef(false);

  async function submitAlias(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (addingAliasRef.current) return;
    const trimmedName = aliasName.trim().replace(/\s+/gu, " ");
    const nameKey = entityNameKey(trimmedName);
    if (!nameKey) {
      setAliasStatus("Enter an alias.");
      return;
    }
    if (nameKey === entityNameKey(entity.name)) {
      setAliasStatus("An alias must differ from the canonical name.");
      return;
    }
    if (aliases.some((alias) => entityNameKey(alias.name) === nameKey)) {
      setAliasStatus("That alias already exists for this entity.");
      return;
    }

    try {
      addingAliasRef.current = true;
      await addAlias.mutateAsync({ entityId: entity.entity_id, name: trimmedName });
      addingAliasRef.current = false;
      setAliasName("");
      setAliasStatus(`${trimmedName} was added as an alias.`);
    } catch (error) {
      addingAliasRef.current = false;
      setAliasStatus(entityCurationErrorMessage(error));
    }
  }

  return (
    <section className="mt-8 rounded-xl border border-outline-variant bg-surface-container-low p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-title font-semibold">Manage entity</h2>
          <p className="mt-1 text-body-sm text-on-surface-variant">
            Add exact alternate spellings or merge a duplicate into another canonical entity.
          </p>
        </div>
        <MergeEntityDialog detail={detail} onNavigateCanonical={onNavigateCanonical} />
      </div>

      <dl className="mt-5 grid gap-3 rounded-lg bg-surface-container px-4 py-3 sm:grid-cols-2">
        <div>
          <dt className="text-caption text-muted-foreground">Canonical name</dt>
          <dd className="font-label text-body-sm font-semibold text-on-surface">{entity.name}</dd>
        </div>
        <div>
          <dt className="text-caption text-muted-foreground">Type</dt>
          <dd className="font-label text-body-sm font-semibold text-on-surface">
            {entityTypeLabel(entity.entity_type)}
          </dd>
        </div>
      </dl>

      <div className="mt-5">
        <h3 className="font-label text-body-sm font-semibold">Aliases</h3>
        {aliases.length === 0 ? (
          <p className="mt-2 text-body-sm text-muted-foreground">No aliases yet.</p>
        ) : (
          <ul className="mt-2 divide-y divide-outline-variant rounded-lg border border-outline-variant bg-surface">
            {aliases.map((alias) => (
              <AliasRow
                key={alias.alias_id ?? `merged-${alias.source_entity_id}`}
                alias={alias}
                entityId={entity.entity_id}
                onStatus={setAliasStatus}
              />
            ))}
          </ul>
        )}
      </div>

      <form className="mt-5" onSubmit={submitAlias} noValidate>
        <label htmlFor="entity-alias" className="font-label text-body-sm font-semibold">
          Add alias
        </label>
        <p id="entity-alias-description" className="mt-1 text-caption text-muted-foreground">
          Alternate spelling for {entity.name}; its type remains {entity.entity_type}.
        </p>
        <div className="mt-2 flex flex-col gap-2 sm:flex-row">
          <Input
            id="entity-alias"
            name="entity-alias"
            value={aliasName}
            onChange={(event) => setAliasName(event.target.value)}
            aria-describedby="entity-alias-description"
            autoComplete="off"
          />
          <Button type="submit" disabled={addAlias.isPending}>
            {addAlias.isPending ? "Adding…" : "Add alias"}
          </Button>
        </div>
      </form>
      {aliasStatus && (
        <p
          role="status"
          aria-live="polite"
          className="mt-3 text-body-sm text-on-surface-variant"
        >
          {aliasStatus}
        </p>
      )}
    </section>
  );
}

function AliasRow({
  alias,
  entityId,
  onStatus,
}: {
  alias: EntityAlias;
  entityId: number;
  onStatus: (status: string) => void;
}) {
  const removeAlias = useRemoveEntityAlias();
  const [open, setOpen] = useState(false);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const removingRef = useRef(false);
  const isManualAlias = alias.alias_id !== null;

  function changeOpen(nextOpen: boolean) {
    if (!nextOpen && removingRef.current) return;
    setOpen(nextOpen);
    if (!nextOpen) setRemoveError(null);
  }

  async function remove() {
    if (alias.alias_id === null || removingRef.current) return;
    removingRef.current = true;
    try {
      await removeAlias.mutateAsync({ entityId, aliasId: alias.alias_id });
      setOpen(false);
      onStatus(`${alias.name} was removed.`);
    } catch (error) {
      removingRef.current = false;
      setRemoveError(entityCurationErrorMessage(error));
    }
  }

  return (
    <li className="flex min-h-11 items-center justify-between gap-3 px-3 py-2">
      <span className="min-w-0 break-words text-body-sm text-on-surface">{alias.name}</span>
      {isManualAlias ? (
        <AlertDialog open={open} onOpenChange={changeOpen}>
          <AlertDialogTrigger asChild>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              aria-label={`Remove alias ${alias.name}`}
            >
              Remove
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent
            onOpenAutoFocus={(event) => {
              event.preventDefault();
              cancelRef.current?.focus();
            }}
          >
            <AlertDialogHeader>
              <AlertDialogTitle>Remove {alias.name}?</AlertDialogTitle>
              <AlertDialogDescription>
                Future extraction will stop resolving this spelling to the canonical entity. Existing mentions will not change.
              </AlertDialogDescription>
            </AlertDialogHeader>
            {removeError && (
              <p role="status" aria-live="polite" className="mt-3 text-body-sm text-status-failed">
                {removeError}
              </p>
            )}
            <AlertDialogFooter>
              <AlertDialogCancel ref={cancelRef} aria-label="Cancel alias removal">
                Cancel
              </AlertDialogCancel>
              <AlertDialogAction
                aria-label={`Confirm remove alias ${alias.name}`}
                disabled={removeAlias.isPending}
                onClick={() => void remove()}
              >
                {removeAlias.isPending ? "Removing…" : "Remove alias"}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      ) : (
        <Badge>Merged name</Badge>
      )}
    </li>
  );
}

function MergeEntityDialog({
  detail,
  onNavigateCanonical,
}: {
  detail: EntityDetail;
  onNavigateCanonical: (entityId: number, statusMessage?: string) => void;
}) {
  const { entity } = detail;
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [mergeError, setMergeError] = useState<string | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const submittingRef = useRef(false);
  const attemptRef = useRef<{ targetId: number; key: string } | null>(null);
  const merge = useMergeEntities();
  const { data: groups = [], isFetching } = useEntities(search, entity.entity_type, 50, {
    enabled: open,
  });

  const seenIds = new Set<number>();
  const candidates = groups.flatMap((group) =>
    group.entities.filter((candidate) => {
      if (
        candidate.entity_id === entity.entity_id ||
        candidate.entity_type !== entity.entity_type ||
        seenIds.has(candidate.entity_id)
      ) {
        return false;
      }
      seenIds.add(candidate.entity_id);
      return true;
    }),
  );
  const selected = candidates.find((candidate) => candidate.entity_id === selectedId) ?? null;

  function changeOpen(nextOpen: boolean) {
    if (!nextOpen && submittingRef.current) return;
    setOpen(nextOpen);
    if (!nextOpen) {
      setSearch("");
      setSelectedId(null);
      setMergeError(null);
      attemptRef.current = null;
    }
  }

  function selectTarget(candidate: EntityResult) {
    setSelectedId(candidate.entity_id);
    setMergeError(null);
    if (attemptRef.current?.targetId !== candidate.entity_id) attemptRef.current = null;
  }

  async function confirmMerge() {
    if (!selected || submittingRef.current) return;
    submittingRef.current = true;
    setMergeError(null);
    const attempt = attemptRef.current?.targetId === selected.entity_id
      ? attemptRef.current
      : { targetId: selected.entity_id, key: newMergeKey(entity.entity_id, selected.entity_id) };
    attemptRef.current = attempt;
    try {
      const result = await merge.mutateAsync({
        sourceId: entity.entity_id,
        targetEntityId: selected.entity_id,
        idempotencyKey: attempt.key,
        affectedDocumentIds: detail.documents.map((document) => document.document_id),
      });
      setOpen(false);
      setSearch("");
      setSelectedId(null);
      setMergeError(null);
      attemptRef.current = null;
      onNavigateCanonical(
        result.entity.entity_id,
        `${entity.name} was merged into ${result.entity.name}.`,
      );
    } catch (error) {
      submittingRef.current = false;
      setMergeError(entityCurationErrorMessage(error));
    }
  }

  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger asChild>
        <Button type="button" variant="destructive">
          Merge into…
        </Button>
      </DialogTrigger>
      <DialogContent
        className="max-h-[85vh] overflow-y-auto p-6"
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          searchRef.current?.focus();
        }}
      >
        <DialogHeader>
          <DialogTitle>Merge {entity.name} into another entity</DialogTitle>
          <DialogDescription>
            Choose one active {entity.entity_type} entity. This moves mentions and retires the current entity as a redirect.
          </DialogDescription>
        </DialogHeader>

        <label htmlFor="merge-target-search" className="font-label text-body-sm font-semibold">
          Search merge targets
        </label>
        <Input
          ref={searchRef}
          id="merge-target-search"
          name="merge-target-search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") event.preventDefault();
          }}
          className="mt-2"
          autoComplete="off"
        />

        <fieldset className="mt-4">
          <legend className="font-label text-body-sm font-semibold">Select destination</legend>
          <div className="mt-2 max-h-52 space-y-2 overflow-y-auto rounded-lg border border-outline-variant p-2">
            {candidates.map((candidate) => (
              <label
                key={candidate.entity_id}
                className="flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 hover:bg-surface-container"
              >
                <input
                  type="radio"
                  name="merge-target"
                  value={candidate.entity_id}
                  checked={selectedId === candidate.entity_id}
                  onChange={() => selectTarget(candidate)}
                />
                <span className="min-w-0 flex-1">
                  <span className="block font-label text-body-sm font-semibold">{candidate.name}</span>
                  <span className="block text-caption text-muted-foreground">
                    {documentCountLabel(candidate.document_count)}
                  </span>
                </span>
              </label>
            ))}
            {!isFetching && candidates.length === 0 && (
              <p className="px-3 py-2 text-body-sm text-muted-foreground">
                No eligible same-type entities found.
              </p>
            )}
            {isFetching && (
              <p className="px-3 py-2 text-body-sm text-muted-foreground">Searching…</p>
            )}
          </div>
        </fieldset>

        {selected && (
          <div
            data-testid="merge-summary"
            className="mt-4 rounded-lg border border-error/20 bg-error-container px-4 py-3 text-body-sm text-on-surface"
          >
            <p className="font-semibold">{entity.name} → {selected.name}</p>
            <p className="mt-1">
              The resulting name will be {selected.name}. {documentCountLabel(entity.document_count)} will be moved.
              {" "}/entities/{entity.entity_id} will redirect to /entities/{selected.entity_id}.
            </p>
          </div>
        )}

        {mergeError && (
          <p role="status" aria-live="polite" className="mt-3 text-body-sm text-status-failed">
            {mergeError}
          </p>
        )}

        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => changeOpen(false)}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="destructive"
            aria-label={`Merge ${entity.name} into selected entity`}
            disabled={!selected || merge.isPending}
            onClick={() => void confirmMerge()}
          >
            {merge.isPending ? "Merging…" : "Merge entity"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
