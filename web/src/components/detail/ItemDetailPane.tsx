import { ChevronDown, ChevronRight, ExternalLink, Loader2, Tag } from "lucide-react";
import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { formatRelativeTime, originLabel } from "@/components/shared/SourceIcon";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import {
  useArchiveInboxItem,
  useDeleteDocument,
  useDocument,
  useDocumentEntities,
  useDocumentLinks,
  useReprocessDocument,
} from "@/data/hooks";
import { resolveLinkType } from "@/lib/registries/linkType";
import { SOURCE_KIND_REGISTRY, resolveSourceKind } from "@/lib/registries/sourceKind";
import { cn } from "@/lib/utils";
import { useSetSelectedId } from "@/hooks/useSelection";

export type DetailMode = "inbox" | "library" | "ask";

interface ItemDetailPaneProps {
  documentId: string | null;
  mode: DetailMode;
  scrollToChunkId?: number | null;
}

const ENTITY_CHIP_LIMIT = 8;

interface DevStreamMetaBlockProps {
  sourceName: string;
  sourceMeta: Record<string, unknown>;
}

function DevStreamMetaBlock({ sourceName, sourceMeta }: DevStreamMetaBlockProps) {
  const url = typeof sourceMeta.url === "string" ? sourceMeta.url : undefined;

  if (sourceName === "github") {
    const repo = typeof sourceMeta.repo === "string" ? sourceMeta.repo : null;
    const number = sourceMeta.number != null ? String(sourceMeta.number) : null;
    const state = typeof sourceMeta.state === "string" ? sourceMeta.state : null;
    const author = typeof sourceMeta.author === "string" ? sourceMeta.author : null;
    const labels = Array.isArray(sourceMeta.labels)
      ? (sourceMeta.labels as string[])
      : [];
    const stateColor =
      state === "open"
        ? "text-status-ready"
        : state === "closed"
          ? "text-status-failed"
          : "text-outline";

    return (
      <section className="rounded-xl border border-outline-variant bg-surface-container-low p-4">
        <h3 className="mb-3 font-label text-micro font-bold uppercase tracking-[0.2em] text-secondary">
          GitHub Pull Request
        </h3>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 font-label text-caption">
          {repo && number && (
            <>
              <dt className="text-outline">Repo</dt>
              <dd>
                {repo} <span className="text-muted-foreground">#{number}</span>
              </dd>
            </>
          )}
          {state && (
            <>
              <dt className="text-outline">State</dt>
              <dd className={stateColor}>{state}</dd>
            </>
          )}
          {author && (
            <>
              <dt className="text-outline">Author</dt>
              <dd>{author}</dd>
            </>
          )}
          {labels.length > 0 && (
            <>
              <dt className="flex items-center gap-1 text-outline">
                <Tag className="h-3 w-3" />
                Labels
              </dt>
              <dd className="flex flex-wrap gap-1">
                {labels.map((label) => (
                  <span
                    key={label}
                    className="rounded-full bg-surface-container px-2 py-0.5 font-mono text-micro text-on-surface-variant"
                  >
                    {label}
                  </span>
                ))}
              </dd>
            </>
          )}
          {url && (
            <>
              <dt className="text-outline">Link</dt>
              <dd>
                <a
                  href={url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  View on GitHub
                  <ExternalLink className="h-3 w-3" />
                </a>
              </dd>
            </>
          )}
        </dl>
      </section>
    );
  }

  if (sourceName === "jira") {
    const project = typeof sourceMeta.project === "string" ? sourceMeta.project : null;
    const key = typeof sourceMeta.key === "string" ? sourceMeta.key : null;
    const status = typeof sourceMeta.status === "string" ? sourceMeta.status : null;
    const issueType = typeof sourceMeta.issue_type === "string" ? sourceMeta.issue_type : null;
    const assignee = typeof sourceMeta.assignee === "string" ? sourceMeta.assignee : null;

    return (
      <section className="rounded-xl border border-outline-variant bg-surface-container-low p-4">
        <h3 className="mb-3 font-label text-micro font-bold uppercase tracking-[0.2em] text-secondary">
          Jira Issue
        </h3>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 font-label text-caption">
          {project && key && (
            <>
              <dt className="text-outline">Key</dt>
              <dd>
                {project} / <span className="font-mono font-bold">{key}</span>
              </dd>
            </>
          )}
          {status && (
            <>
              <dt className="text-outline">Status</dt>
              <dd>{status}</dd>
            </>
          )}
          {issueType && (
            <>
              <dt className="text-outline">Type</dt>
              <dd>{issueType}</dd>
            </>
          )}
          {assignee && (
            <>
              <dt className="text-outline">Assignee</dt>
              <dd>{assignee}</dd>
            </>
          )}
          {url && (
            <>
              <dt className="text-outline">Link</dt>
              <dd>
                <a
                  href={url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  View in Jira
                  <ExternalLink className="h-3 w-3" />
                </a>
              </dd>
            </>
          )}
        </dl>
      </section>
    );
  }

  return null;
}

export function ItemDetailPane({
  documentId,
  mode,
  scrollToChunkId,
}: ItemDetailPaneProps) {
  const setSelected = useSetSelectedId();
  const { data: doc, isLoading, isError, error } = useDocument(documentId);
  const { data: entities = [] } = useDocumentEntities(documentId);
  const { data: links = [] } = useDocumentLinks(documentId);
  const archive = useArchiveInboxItem();
  const reprocess = useReprocessDocument();
  const deleteDoc = useDeleteDocument();
  const [showAllEntities, setShowAllEntities] = useState(false);
  const [readerOpen, setReaderOpen] = useState(true);
  const [metaOpen, setMetaOpen] = useState(false);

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
        <Loader2 className="h-5 w-5 animate-spin text-outline motion-reduce:animate-none" />
      </div>
    );
  }

  if (isError || !doc) {
    return (
      <div className="p-4 text-status-failed text-body">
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
        <ScrollArea className="flex-1">
          <div className="mx-auto w-full min-w-0 max-w-[800px] space-y-8 break-words p-8 pb-24 md:p-12">
            <header className="space-y-4">
              <div className="flex flex-wrap items-center gap-3">
                <span className="rounded-full border border-outline-variant bg-surface-container px-3 py-1 font-label text-micro font-bold uppercase tracking-widest text-primary">
                  {kindLabel}
                </span>
                <span className="font-label text-micro font-bold uppercase tracking-widest text-outline">
                  {[origin, formatRelativeTime(doc.created_at)].filter(Boolean).join(" · ")}
                </span>
              </div>
              <h2 className="font-display text-3xl font-bold leading-[1.15] text-on-surface">
                {doc.title}
              </h2>
              {doc.external_id && (
                <p className="font-label text-micro text-outline">
                  <span className="break-all font-mono">{doc.external_id}</span>
                </p>
              )}
            </header>

            {doc.status !== "ready" && (
              <section className="rounded-xl border border-outline-variant bg-surface-container-low p-4">
                {doc.status === "processing" && (
                  <div className="flex items-center gap-2 text-body">
                    <Loader2 className="h-4 w-4 animate-spin text-status-processing motion-reduce:animate-none" />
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
                      Retry
                    </Button>
                  </div>
                )}
                {doc.status === "pending" && (
                  <p className="text-body-md text-on-surface-variant">Queued for processing</p>
                )}
              </section>
            )}

            {(doc.source_name === "github" || doc.source_name === "jira") && (
              <DevStreamMetaBlock sourceName={doc.source_name} sourceMeta={doc.source_meta} />
            )}

            <section className="relative overflow-hidden rounded-2xl border border-outline-variant bg-surface-container p-8">
              <h3 className="mb-4 flex items-center gap-2 font-label text-micro font-bold uppercase tracking-[0.2em] text-secondary">
                Automated Intelligence
              </h3>
              {doc.summary?.content ? (
                <MarkdownContent content={doc.summary.content} className="text-body-md" />
              ) : doc.status === "ready" ? (
                <p className="text-body-md text-on-surface-variant">No summary</p>
              ) : null}
            </section>

            <Collapsible open={readerOpen} onOpenChange={setReaderOpen}>
              <CollapsibleTrigger className="flex w-full items-center gap-1 font-label text-label-md font-medium text-outline hover:text-on-surface">
                {readerOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                Reader
              </CollapsibleTrigger>
              <CollapsibleContent>
                {doc.normalized_content ? (
                  <MarkdownContent
                    content={doc.normalized_content}
                    className="mt-4 max-w-[70ch] text-body-lg text-on-surface/80"
                  />
                ) : (
                  <p className="mt-4 text-body-md text-on-surface-variant">No content yet</p>
                )}
                {scrollToChunkId && (
                  <p className="mt-2 font-label text-micro text-secondary">
                    Citation anchor: chunk #{scrollToChunkId}
                  </p>
                )}
              </CollapsibleContent>
            </Collapsible>

            {entities.length > 0 && (
              <section>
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
              <section>
                <h3 className="mb-4 font-label text-micro font-bold uppercase tracking-widest text-outline">
                  Related intelligence
                </h3>
                <ul className="space-y-3">
                  {links.map((link) => {
                    const lt = resolveLinkType(link.link_type);
                    const Icon = lt.icon;
                    return (
                      <li key={link.link_id}>
                        <button
                          type="button"
                          className="flex w-full items-start gap-4 rounded-xl border border-outline-variant bg-surface-container-low p-4 text-left transition-all hover:border-secondary"
                          onClick={() => setSelected(link.other_document_id)}
                        >
                          <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", lt.colorClass)} />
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

            <Collapsible open={metaOpen} onOpenChange={setMetaOpen}>
              <CollapsibleTrigger className="flex w-full items-center gap-1 font-label text-label-md text-outline hover:text-on-surface">
                {metaOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                Metadata
              </CollapsibleTrigger>
              <CollapsibleContent>
                <dl className="mt-2 space-y-1 font-label text-caption">
                  <div className="flex gap-2">
                    <dt className="text-outline">content_type</dt>
                    <dd className="font-mono">{doc.content_type}</dd>
                  </div>
                  <div className="flex gap-2">
                    <dt className="text-muted-foreground">source</dt>
                    <dd>{kindLabel}</dd>
                  </div>
                  <div className="flex gap-2">
                    <dt className="text-muted-foreground">id</dt>
                    <dd className="font-mono text-micro">{doc.id}</dd>
                  </div>
                  {Object.entries(doc.source_meta).map(([key, value]) => (
                    <div key={key} className="flex gap-2">
                      <dt className="shrink-0 text-muted-foreground">{key}</dt>
                      <dd className="break-all font-mono text-micro">{String(value)}</dd>
                    </div>
                  ))}
                </dl>
              </CollapsibleContent>
            </Collapsible>
          </div>
        </ScrollArea>

        <div className="sticky bottom-0 flex flex-wrap gap-2 border-t border-outline-variant bg-surface/95 p-4 backdrop-blur-md">
          {mode === "inbox" && (
            <>
              <Button size="sm" onClick={() => archive.mutate(doc.id)}>
                Archive
              </Button>
              {sourceUrl && (
                <Button size="sm" variant="outline" asChild>
                  <a href={sourceUrl} target="_blank" rel="noreferrer">
                    <ExternalLink className="h-3.5 w-3.5" />
                    Open source
                  </a>
                </Button>
              )}
            </>
          )}
          {mode === "library" && (
            <>
              {sourceUrl && (
                <Button size="sm" variant="outline" asChild>
                  <a href={sourceUrl} target="_blank" rel="noreferrer">
                    <ExternalLink className="h-3.5 w-3.5" />
                    Open source
                  </a>
                </Button>
              )}
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  void navigator.clipboard.writeText(window.location.href);
                }}
              >
                Copy link
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => reprocess.mutate(doc.id)}
                disabled={reprocess.isPending}
              >
                Re-process
              </Button>
              <Button
                size="sm"
                variant="destructive"
                onClick={() => {
                  deleteDoc.mutate(doc.id);
                  setSelected(null);
                }}
              >
                Delete
              </Button>
            </>
          )}
          {mode === "ask" && sourceUrl && (
            <Button size="sm" variant="outline" asChild>
              <a href={sourceUrl} target="_blank" rel="noreferrer">
                <ExternalLink className="h-3.5 w-3.5" />
                Open source
              </a>
            </Button>
          )}
        </div>
      </div>
    </TooltipProvider>
  );
}
