import { Icon } from "@/components/ui/icon";
import { useEffect, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { RelatedDocumentsCard } from "@/components/connections/RelatedDocumentsCard";
import { UnderstandingPanel } from "./UnderstandingPanel";
import { formatRelativeTime, originLabel, sectionAnchor } from "@/lib/utils";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { Button } from "@/components/ui/button";
import { UndoToast } from "@/components/shell/UndoToast";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import {
  useArchiveInboxItem,
  useCancelInboxSnooze,
  useDocument,
  useDocumentEntities,
  useDocumentLinks,
  useInbox,
  useReprocessDocument,
  useSnoozeInboxItem,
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

function localSnoozeTime(instant: string): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZoneName: "short",
  }).format(new Date(instant));
}

export function ItemDetailPane({
  documentId,
  mode,
  onClose,
}: ItemDetailPaneProps) {
  const setSelected = useSetSelectedId();
  const { data: doc, isLoading, isError, error } = useDocument(documentId);
  const readyId = doc?.status === "ready" ? documentId : null;
  const { data: entities = [] } = useDocumentEntities(readyId);
  const { data: links = [] } = useDocumentLinks(readyId);
  const { data: inboxData } = useInbox("all");
  const { data: snoozedInboxData } = useInbox("snoozed");
  const archive = useArchiveInboxItem();
  const snooze = useSnoozeInboxItem();
  const cancelSnooze = useCancelInboxSnooze();
  const reprocess = useReprocessDocument();
  const [showAllEntities, setShowAllEntities] = useState(false);
  const [reprocessError, setReprocessError] = useState<string | null>(null);
  const [snoozeOpen, setSnoozeOpen] = useState(false);
  const [snoozeInput, setSnoozeInput] = useState("");
  const [snoozeError, setSnoozeError] = useState<string | null>(null);
  const [snoozeUndo, setSnoozeUndo] = useState<{ id: string; until: string } | null>(null);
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
  const rawIntelligenceSummary = doc.summary?.abstract ?? doc.summary?.summary ?? null;
  const intelligenceSummary = rawIntelligenceSummary
    ? stripDuplicateLeadingTitle(rawIntelligenceSummary, doc.title).trim()
    : null;
  const captureErrors: Record<string, string> = {
    superseded_source_capture: "This interrupted capture was superseded by the source’s current record.",
    source_unavailable: "The original source is unavailable. Reimport this item to analyze it.",
    source_changed: "The source changed during analysis. Retry to use the latest version.",
  };
  const failureMessage = doc.error_message ? captureErrors[doc.error_message] ?? doc.error_message : null;
  const retryDocument = () => {
    setReprocessError(null);
    reprocess.mutate(doc.id, {
      onError: () => {
        setReprocessError("Retry could not be queued. Refresh this item and try again.");
      },
    });
  };
  const scheduledUntil =
    snoozedInboxData?.items.find((item) => item.document.id === doc.id)?.snoozed_until ?? null;
  const deviceTimeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const submitSnooze = (until: string) => {
    const date = new Date(until);
    if (Number.isNaN(date.getTime()) || date.getTime() <= Date.now()) {
      setSnoozeError("Choose a future date and time.");
      return;
    }
    setSnoozeError(null);
    snooze.mutate(
      { id: doc.id, until: date.toISOString(), expectedUntil: scheduledUntil },
      {
        onSuccess: (canonicalUntil) => {
          setSnoozeOpen(false);
          setSnoozeInput("");
          setSnoozeUndo({ id: doc.id, until: canonicalUntil });
          if (!scheduledUntil) {
            const items = inboxData?.items ?? [];
            setSelected(selectAdjacentId(items, doc.id, (item) => item.document.id));
          }
        },
        onError: (error) =>
          setSnoozeError(error instanceof Error ? error.message : "Could not snooze this item."),
      },
    );
  };
  const cancelCurrentSnooze = (expectedUntil: string, dismissUndo = true) => {
    setSnoozeError(null);
    cancelSnooze.mutate(
      { id: doc.id, expectedUntil },
      {
        onSuccess: () => {
          if (dismissUndo) setSnoozeUndo(null);
          setSnoozeOpen(false);
        },
        onError: (error) =>
          setSnoozeError(error instanceof Error ? error.message : "Could not cancel snooze."),
      },
    );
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
              <>
                {!scheduledUntil && (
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
                <button
                  type="button"
                  className="font-label text-micro font-bold tracking-widest text-on-surface-variant transition-colors hover:text-secondary"
                  onClick={() => {
                    setSnoozeOpen((open) => !open);
                    setSnoozeError(null);
                  }}
                >
                  {scheduledUntil ? "CHANGE SNOOZE" : "SNOOZE"}
                </button>
                {scheduledUntil && (
                  <button
                    type="button"
                    className="font-label text-micro font-bold tracking-widest text-on-surface-variant transition-colors hover:text-secondary"
                    onClick={() => cancelCurrentSnooze(scheduledUntil)}
                    disabled={cancelSnooze.isPending}
                  >
                    UNSNOOZE
                  </button>
                )}
              </>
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

        {mode === "inbox" && snoozeOpen && (
          <form
            className="flex flex-wrap items-end gap-2 border-b border-outline-variant bg-surface-container-low px-gutter py-3"
            onSubmit={(event) => {
              event.preventDefault();
              submitSnooze(snoozeInput);
            }}
          >
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => submitSnooze(new Date(Date.now() + 4 * 60 * 60_000).toISOString())}
            >
              Later today
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => submitSnooze(new Date(Date.now() + 24 * 60 * 60_000).toISOString())}
            >
              Tomorrow
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => submitSnooze(new Date(Date.now() + 7 * 24 * 60 * 60_000).toISOString())}
            >
              Next week
            </Button>
            <label className="font-label text-caption text-on-surface-variant" htmlFor="snooze-until">
              Custom time ({deviceTimeZone})
              <input
                id="snooze-until"
                type="datetime-local"
                value={snoozeInput}
                onChange={(event) => setSnoozeInput(event.target.value)}
                className="ml-2 rounded border border-outline-variant bg-surface px-2 py-1 text-on-surface"
              />
            </label>
            <p className="basis-full font-label text-micro text-on-surface-variant">
              Custom times use this device timezone and are stored as an absolute UTC instant.
            </p>
            <Button type="submit" size="sm" disabled={snooze.isPending || !snoozeInput}>
              {snooze.isPending ? "Saving…" : "Save"}
            </Button>
            {snoozeError && (
              <p role="alert" className="basis-full text-caption text-status-failed">
                {snoozeError}
              </p>
            )}
          </form>
        )}

        <ScrollArea className="flex-1">
          <article ref={articleRef} className="mx-auto w-full max-w-200 space-y-10 p-4 pb-24 sm:p-8 md:p-12">
            <header className="space-y-6">
              <div className="flex flex-wrap items-center gap-3">
                <span className="rounded-full border border-outline-variant bg-surface-container px-3 py-1 font-label text-micro font-bold uppercase tracking-widest text-primary">
                  {kindLabel}
                </span>
                {scheduledUntil && (
                  <span className="font-label text-micro font-bold uppercase tracking-widest text-secondary">
                    Snoozed until {localSnoozeTime(scheduledUntil)}
                  </span>
                )}
                <span className="font-label text-micro font-bold uppercase tracking-widest text-outline">
                  {[origin, formatRelativeTime(doc.created_at)].filter(Boolean).join(" · ")}
                </span>
              </div>
              <h2 className="font-display text-2xl font-bold leading-snug text-on-surface">
                {unescapeMarkdown(doc.title ?? "")}
              </h2>
              {doc.status !== "ready" && (
                <section className="rounded-xl border border-outline-variant bg-surface-container-low p-4">
                  {doc.status === "processing" && (
                    <div className="flex items-center gap-2 text-body">
                      <Icon name="progress_activity" className="text-base animate-spin text-status-processing motion-reduce:animate-none" />
                      <span>
                        {doc.processing_stage === "understanding" ? "Waiting for document understanding to finish"
                          : typeof doc.source_meta.stage === "string" ? `Processing — ${doc.source_meta.stage}` : "Processing"}
                      </span>
                    </div>
                  )}
                  {doc.status === "failed" && (
                    <div className="space-y-2">
                      <StatusMarker status="failed" />
                      <p className="text-body text-status-failed">{failureMessage}</p>
                      {doc.error_message !== "superseded_source_capture" && <Button size="sm" variant="outline" onClick={retryDocument} disabled={reprocess.isPending}>
                        {reprocess.isPending ? "Queuing…" : "Retry"}
                      </Button>}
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
              <section className="relative overflow-hidden rounded-2xl border border-outline-variant bg-surface-container p-5 sm:p-6">
                <div className="mb-4 flex items-center gap-2 font-label text-micro font-bold uppercase tracking-[0.2em] text-secondary">
                  Automated Intelligence
                </div>
                <MarkdownContent content={intelligenceSummary} headingScale="compact" className="text-body-md" />
              </section>
            )}

            {doc.error_message !== "superseded_source_capture" && <UnderstandingPanel key={doc.id} documentId={doc.id} documentStatus={doc.status} />}
            {readyId && <RelatedDocumentsCard key={`connections:${doc.id}`} documentId={doc.id} />}

            {articleContent ? (
              <section ref={readerContentRef} data-article-body>
                <h3 className="mb-6 border-b border-outline-variant pb-3 font-display text-xl text-on-surface">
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
      {snoozeUndo && (
        <UndoToast
          key={`${snoozeUndo.id}:${snoozeUndo.until}`}
          message="Snoozed"
          onUndo={() => cancelCurrentSnooze(snoozeUndo.until, false)}
          onDismiss={() => setSnoozeUndo(null)}
        />
      )}
    </TooltipProvider>
  );
}
