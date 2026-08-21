import { Icon } from "@/components/ui/icon";
import { useEffect, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { formatRelativeTime, originLabel, sectionAnchor } from "@/lib/utils";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import {
  useArchiveInboxItem,
  useDocument,
  useDocumentEntities,
  useDocumentLinks,
  useInbox,
  useReprocessDocument,
} from "@/data/hooks";
import { resolveLinkType } from "@/lib/registries/linkType";
import { SOURCE_KIND_REGISTRY, resolveSourceKind } from "@/lib/registries/sourceKind";
import { selectAdjacentId } from "@/lib/selection";
import { cn, stripDuplicateLeadingTitle, unescapeMarkdown } from "@/lib/utils";
import { useSetSelectedId } from "@/hooks/useSelection";
import { useCitationJump } from "@/hooks/useCitationJump";
import { isTauriRuntime, openExternalUrl } from "@/lib/external-navigation";
import { ReaderFind } from "./readerFind";
import { useReaderPreferences } from "@/hooks/useReaderPreferences";

export type DetailMode = "inbox" | "library" | "ask";

interface ItemDetailPaneProps {
  documentId: string | null;
  mode: DetailMode;
  onClose?: () => void;
}

const ENTITY_CHIP_LIMIT = 8;

export function ItemDetailPane({
  documentId,
  mode,
  onClose,
}: ItemDetailPaneProps) {
  const setSelected = useSetSelectedId();
  const { data: doc, isLoading, isError, error } = useDocument(documentId);
  const { data: entities = [] } = useDocumentEntities(documentId);
  const { data: links = [] } = useDocumentLinks(documentId);
  const { data: inboxData } = useInbox("all");
  const archive = useArchiveInboxItem();
  const reprocess = useReprocessDocument();
  const [showAllEntities, setShowAllEntities] = useState(false);
  const [reprocessError, setReprocessError] = useState<string | null>(null);
  const articleRef = useRef<HTMLElement | null>(null);
  const readerContentRef = useRef<HTMLElement | null>(null);
  const { target: citationTarget, clear: clearCitationJump } = useCitationJump();
  const { preferences: readerPreferences } = useReaderPreferences();

  // When a citation is clicked, the matching document is opened via the URL
  // selection param; once that document has rendered here, scroll to the cited
  // chunk (anchored by section_path, then by text, then the article top) and
  // briefly highlight it. The target is single-use and cleared once consumed.
  useEffect(() => {
    if (!citationTarget || !doc || citationTarget.document_id !== documentId) return;
    const article = articleRef.current;
    if (!article) return;

    const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const behavior: ScrollBehavior = reducedMotion ? "auto" : "smooth";

    const anchorSlug = sectionAnchor(citationTarget.section_path);
    let targetEl: HTMLElement | null = null;
    if (anchorSlug) {
      targetEl = article.querySelector(`#${CSS.escape(anchorSlug)}`);
    }
    if (!targetEl && citationTarget.text) {
      const needle = citationTarget.text.trim().slice(0, 80).toLowerCase();
      if (needle) {
        const candidates = article.querySelectorAll("p, li, h1, h2, h3, h4");
        for (const el of candidates) {
          if (el.textContent && el.textContent.toLowerCase().includes(needle)) {
            targetEl = el as HTMLElement;
            break;
          }
        }
      }
    }
    const flashEl = targetEl ?? article.querySelector("[data-article-body]") ?? article;
    const runFlash = () => {
      flashEl.classList.add("citation-flash");
      window.setTimeout(() => flashEl.classList.remove("citation-flash"), 1600);
    };
    const focusAndFlash = () => {
      if (targetEl) {
        targetEl.scrollIntoView({ block: "center", behavior });
      } else {
        article.scrollIntoView({ block: "start", behavior });
      }
      runFlash();
      // Clear only after acting; clearing earlier would re-render and trigger
      // this effect's cleanup, cancelling the frame before it ever fired.
      clearCitationJump();
    };

    const frame = window.requestAnimationFrame(focusAndFlash);
    return () => window.cancelAnimationFrame(frame);
  }, [citationTarget, doc, documentId, clearCitationJump]);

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
    doc.url && /^https?:\/\//.test(doc.url) ? doc.url : undefined;
  const articleContent = doc.normalized_content
    ? stripDuplicateLeadingTitle(doc.normalized_content, doc.title)
    : null;
  const intelligenceSummary = doc.summary?.abstract ?? doc.summary?.summary ?? null;
  const retryDocument = () => {
    setReprocessError(null);
    reprocess.mutate(doc.id, {
      onError: () => {
        setReprocessError("Retry could not be queued. Refresh this item and try again.");
      },
    });
  };

  return (
    <TooltipProvider>
      <div className="flex h-full flex-col">
        <div className="sticky top-0 z-10 flex h-14 items-center justify-between border-b border-outline-variant bg-surface/90 px-gutter backdrop-blur-lg">
          <div className="flex gap-6">
            {onClose && (
              <button
                type="button"
                className="inline-flex min-h-8 items-center gap-1 font-label text-caption font-semibold text-on-surface-variant transition-colors hover:text-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/30"
                onClick={onClose}
              >
                <Icon name="arrow_back" className="text-base" />
                Back to list
              </button>
            )}
            {mode === "inbox" && (
              <button
                type="button"
                className="font-label text-micro font-bold tracking-widest text-on-surface-variant transition-colors hover:text-secondary"
                onClick={() => {
                  const items = inboxData?.items ?? [];
                  archive.mutate(doc.id, {
                    onSuccess: () => {
                      setSelected(selectAdjacentId(items, doc.id, (item) => item.document.id));
                    },
                  });
                }}
              >
                ARCHIVE
              </button>
            )}
          </div>
          <div className="flex items-center gap-4">
            {articleContent && <ReaderFind contentRef={readerContentRef} contentKey={articleContent} />}
            {sourceUrl && (
              <a
                href={sourceUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 font-label text-caption text-on-surface-variant hover:text-secondary"
                onClick={(event) => {
                  if (!isTauriRuntime()) return;

                  event.preventDefault();
                  void openExternalUrl(sourceUrl);
                }}
              >
                <Icon name="open_in_new" className="text-sm" />
                Open source
              </a>
            )}
          </div>
        </div>

        <ScrollArea className="flex-1">
          <article ref={articleRef} className="mx-auto w-full max-w-200 space-y-10 p-4 pb-24 sm:p-8 md:p-12">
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
                      <Button size="sm" variant="outline" onClick={retryDocument} disabled={reprocess.isPending}>
                        {reprocess.isPending ? "Queuing…" : "Retry"}
                      </Button>
                      {reprocessError && (
                        <p role="alert" className="text-body-sm text-status-failed">
                          {reprocessError}
                        </p>
                      )}
                    </div>
                  )}
                  {doc.status === "pending" && (
                    <p className="text-body-md text-on-surface-variant">Queued for processing</p>
                  )}
                </section>
              )}
            </header>

            {intelligenceSummary && (
              <section className="relative overflow-hidden rounded-2xl border border-outline-variant bg-surface-container p-8">
                <div className="mb-4 flex items-center gap-2 font-label text-micro font-bold uppercase tracking-[0.2em] text-secondary">
                  Automated Intelligence
                </div>
                <MarkdownContent content={intelligenceSummary} className="text-body-md" />
              </section>
            )}

            {articleContent ? (
              <section ref={readerContentRef} data-article-body>
                <h3 className="mb-6 border-b border-outline-variant pb-3 font-display text-3xl text-on-surface">
                  Full Article
                </h3>
                <div
                  data-reader-content
                  data-reader-font-size={readerPreferences.fontSize}
                  data-reader-text-width={readerPreferences.textWidth}
                  data-reader-spacing={readerPreferences.spacing}
                >
                  <MarkdownContent
                    content={articleContent}
                    className="reader-prose text-on-surface/85"
                  />
                </div>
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

    </TooltipProvider>
  );
}
