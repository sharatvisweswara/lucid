import { Icon } from "@/components/ui/icon";
import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { formatRelativeTime, originLabel } from "@/lib/utils";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import {
  useArchiveInboxItem,
  useDeleteDocument,
  useDocument,
  useDocumentEntities,
  useDocumentLinks,
  useInbox,
  useReprocessDocument,
} from "@/data/hooks";
import { resolveLinkType } from "@/lib/registries/linkType";
import { SOURCE_KIND_REGISTRY, resolveSourceKind } from "@/lib/registries/sourceKind";
import { cn, unescapeMarkdown } from "@/lib/utils";
import { useSetSelectedId } from "@/hooks/useSelection";

export type DetailMode = "inbox" | "library" | "ask";

interface ItemDetailPaneProps {
  documentId: string | null;
  mode: DetailMode;
  scrollToChunkId?: number | null;
}

const ENTITY_CHIP_LIMIT = 8;

export function ItemDetailPane({
  documentId,
  mode,
  scrollToChunkId,
}: ItemDetailPaneProps) {
  const setSelected = useSetSelectedId();
  const { data: doc, isLoading, isError, error } = useDocument(documentId);
  const { data: entities = [] } = useDocumentEntities(documentId);
  const { data: links = [] } = useDocumentLinks(documentId);
  const { data: inboxData } = useInbox("all");
  const archive = useArchiveInboxItem();
  const reprocess = useReprocessDocument();
  const deleteDoc = useDeleteDocument();
  const [showAllEntities, setShowAllEntities] = useState(false);
  const [isDeleteConfirmOpen, setIsDeleteConfirmOpen] = useState(false);

  if (!documentId) {
    return (
      <div className="flex h-full items-center justify-center p-6 font-body text-body-md text-on-surface-variant">
        Select an item to view details
      </div>
    );
  }

  if (isLoading) {
    return (
      <div className="flex h-full items-center justify-center">
        <Icon name="progress_activity" className="text-xl animate-spin text-outline motion-reduce:animate-none" />
      </div>
    );
  }

  if (isError || !doc) {
    return (
      <div className="p-4 text-body text-status-failed">
        {(error as { message?: string })?.message ?? "Failed to load document"}
      </div>
    );
  }

  const kind = resolveSourceKind(doc.source_name, doc.stream_kind);
  const kindLabel = SOURCE_KIND_REGISTRY[kind].label;
  const origin = originLabel(doc.source_meta);
  const visibleEntities = showAllEntities ? entities : entities.slice(0, ENTITY_CHIP_LIMIT);
  const sourceUrl =
    typeof doc.source_meta.url === "string" ? doc.source_meta.url : undefined;

  return (
    <TooltipProvider>
      <div className="flex h-full flex-col">
        <div className="sticky top-0 z-10 flex h-14 items-center justify-between border-b border-outline-variant bg-surface/90 px-gutter backdrop-blur-lg">
          <div className="flex gap-6">
            {mode === "inbox" && (
              <button
                type="button"
                className="font-label text-micro font-bold tracking-widest text-on-surface-variant transition-colors hover:text-secondary"
                onClick={() => {
                  const items = inboxData?.items ?? [];
                  const idx = items.findIndex((i) => i.document.id === doc.id);
                  archive.mutate(doc.id, {
                    onSuccess: () => {
                      if (items.length <= 1) {
                        setSelected(null);
                      } else if (idx >= items.length - 1) {
                        setSelected(items[idx - 1]!.document.id);
                      } else {
                        setSelected(items[idx + 1]!.document.id);
                      }
                    },
                  });
                }}
              >
                ARCHIVE
              </button>
            )}
            {mode === "library" && (
              <button
                type="button"
                className="font-label text-micro font-bold tracking-widest text-on-surface-variant transition-colors hover:text-secondary"
                onClick={() => reprocess.mutate(doc.id)}
                disabled={reprocess.isPending}
              >
                {reprocess.isPending ? "QUEUING…" : "REPROCESS"}
              </button>
            )}
            {mode === "library" && (
              <button
                type="button"
                className="font-label text-micro font-bold tracking-widest text-secondary transition-colors hover:text-primary"
                onClick={() => setIsDeleteConfirmOpen(true)}
              >
                DELETE
              </button>
            )}
          </div>
          {sourceUrl && (
            <a
              href={sourceUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 font-label text-caption text-on-surface-variant hover:text-secondary"
            >
              <Icon name="open_in_new" className="text-sm" />
              Open source
            </a>
          )}
        </div>

        <ScrollArea className="flex-1">
          <article className="mx-auto w-full max-w-200 space-y-10 p-8 pb-24 md:p-12">
            <header className="space-y-6">
              <div className="flex flex-wrap items-center gap-3">
                <span className="rounded-full border border-outline-variant bg-surface-container px-3 py-1 font-label text-micro font-bold uppercase tracking-widest text-primary">
                  {kindLabel}
                </span>
                <span className="font-label text-micro font-bold uppercase tracking-widest text-outline">
                  {[origin, formatRelativeTime(doc.created_at)].filter(Boolean).join(" · ")}
                </span>
              </div>
              <h2 className="font-display text-4xl font-bold leading-[1.1] text-on-surface">
                {unescapeMarkdown(doc.title ?? "")}
              </h2>
              {doc.status !== "ready" && (
                <section className="rounded-xl border border-outline-variant bg-surface-container-low p-4">
                  {doc.status === "processing" && (
                    <div className="flex items-center gap-2 text-body">
                      <Icon name="progress_activity" className="text-base animate-spin text-status-processing motion-reduce:animate-none" />
                      <span>
                        Processing
                        {typeof doc.source_meta.stage === "string"
                          ? ` — ${doc.source_meta.stage}`
                          : ""}
                      </span>
                    </div>
                  )}
                  {doc.status === "failed" && (
                    <div className="space-y-2">
                      <StatusMarker status="failed" />
                      <p className="text-body text-status-failed">{doc.error_message}</p>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => reprocess.mutate(doc.id)}
                        disabled={reprocess.isPending}
                      >
                        {reprocess.isPending ? "Queuing…" : "Retry"}
                      </Button>
                    </div>
                  )}
                  {doc.status === "pending" && (
                    <p className="text-body-md text-on-surface-variant">Queued for processing</p>
                  )}
                </section>
              )}
            </header>

            {doc.summary?.abstract && (
              <section className="relative overflow-hidden rounded-2xl border border-outline-variant bg-surface-container p-8">
                <div className="mb-4 flex items-center gap-2 font-label text-micro font-bold uppercase tracking-[0.2em] text-secondary">
                  Automated Intelligence
                </div>
                <MarkdownContent content={doc.summary.abstract} className="text-body-md" />
              </section>
            )}

            {doc.normalized_content ? (
              <section>
                <h3 className="mb-6 border-b border-outline-variant pb-3 font-display text-3xl text-on-surface">
                  Full Article
                </h3>
                <MarkdownContent
                  content={doc.normalized_content}
                  className="max-w-[70ch] text-body-lg text-on-surface/85"
                />
                {scrollToChunkId && (
                  <p className="mt-2 font-label text-micro text-secondary">
                    Citation anchor: chunk #{scrollToChunkId}
                  </p>
                )}
              </section>
            ) : (
              <p className="text-body-md text-on-surface-variant">No content yet</p>
            )}

            {entities.length > 0 && (
              <section className="border-t border-outline-variant pt-8">
                <h3 className="mb-4 font-label text-micro font-bold uppercase tracking-widest text-outline">
                  Entities detected
                </h3>
                <div className="flex flex-wrap gap-3">
                  {visibleEntities.map((entity) => (
                    <Tooltip key={entity.entity_id}>
                      <TooltipTrigger asChild>
                        <Link
                          to="/entities/$entityId"
                          params={{ entityId: String(entity.entity_id) }}
                          className="rounded-full border border-transparent bg-surface-container-high px-4 py-1.5 font-label text-caption font-bold text-on-surface transition-all hover:border-secondary"
                        >
                          {entity.name}
                        </Link>
                      </TooltipTrigger>
                      <TooltipContent>{entity.entity_type}</TooltipContent>
                    </Tooltip>
                  ))}
                  {entities.length > ENTITY_CHIP_LIMIT && !showAllEntities && (
                    <button
                      type="button"
                      className="font-label text-caption text-secondary hover:underline"
                      onClick={() => setShowAllEntities(true)}
                    >
                      Show all ({entities.length})
                    </button>
                  )}
                </div>
              </section>
            )}

            {links.length > 0 && (
              <section className="border-t border-outline-variant pt-8">
                <h3 className="mb-4 font-label text-micro font-bold uppercase tracking-widest text-outline">
                  Related intelligence
                </h3>
                <ul className="space-y-3">
                  {links.map((link) => {
                    const lt = resolveLinkType(link.link_type);
                    return (
                      <li key={link.link_id}>
                        <button
                          type="button"
                          className="flex w-full items-start gap-4 rounded-xl border border-outline-variant bg-surface-container-low p-4 text-left transition-all hover:border-secondary"
                          onClick={() => setSelected(link.other_document_id)}
                        >
                          <Icon name={lt.icon} className={cn("mt-0.5 text-base shrink-0", lt.colorClass)} />
                          <div className="min-w-0 flex-1">
                            <p className="truncate font-display font-bold text-on-surface">
                              {link.other_title}
                            </p>
                            <p className="font-label text-micro text-on-surface-variant">
                              {lt.label} · {link.direction}
                              {link.evidence ? ` — ${link.evidence}` : ""}
                            </p>
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}
          </article>
        </ScrollArea>
      </div>

      <Dialog open={isDeleteConfirmOpen} onOpenChange={setIsDeleteConfirmOpen}>
        <DialogContent className="max-w-md p-6">
          <DialogHeader>
            <DialogTitle>Delete document?</DialogTitle>
          </DialogHeader>
          <p className="text-body-md text-on-surface-variant">
            This permanently removes the document and its derived data.
          </p>
          <div className="mt-6 flex justify-end gap-2">
            <Button
              variant="outline"
              onClick={() => setIsDeleteConfirmOpen(false)}
              disabled={deleteDoc.isPending}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                deleteDoc.mutate(doc.id, {
                  onSuccess: () => {
                    setIsDeleteConfirmOpen(false);
                    setSelected(null);
                  },
                });
              }}
              disabled={deleteDoc.isPending}
            >
              {deleteDoc.isPending ? "Deleting..." : "Delete"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </TooltipProvider>
  );
}
