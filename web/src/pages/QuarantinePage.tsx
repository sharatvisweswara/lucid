import { useNavigate } from "@tanstack/react-router";
import { Icon } from "@/components/ui/icon";
import { useCallback, useState } from "react";
import { formatRelativeTime } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
import { UndoToast } from "@/components/shell/UndoToast";
import { VirtualList } from "@/components/shared/VirtualList";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import type { QuarantineItem } from "@/data/types";
import { REJECT_REASONS } from "@/data/types";
import {
  useAdmitQuarantined,
  useQuarantine,
  useQuarantineItem,
  useRejectQuarantined,
  useUnrejectQuarantined,
} from "@/data/hooks";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import { cn } from "@/lib/utils";

// ---- list row ----------------------------------------------------------------

interface QuarantineRowProps {
  item: QuarantineItem;
  selected: boolean;
  onClick: () => void;
}

function QuarantineRow({ item, selected, onClick }: QuarantineRowProps) {
  const topScore = item.scores
    ? Math.max(...Object.values(item.scores))
    : null;
  const topLabel = item.scores
    ? Object.entries(item.scores).sort((a, b) => b[1] - a[1])[0]?.[0]
    : null;

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex w-full flex-col gap-1 border-b border-outline-variant px-4 py-3 text-left transition-colors",
        selected
          ? "bg-secondary/10"
          : "hover:bg-surface-container-low",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <span className="flex-1 truncate font-label text-body font-medium text-on-surface">
          {item.subject ?? item.external_id}
        </span>
        {topScore !== null && (
          <span className="shrink-0 font-label text-micro text-outline">
            {(topScore * 100).toFixed(0)}%
          </span>
        )}
      </div>
      <div className="flex items-center gap-2 font-label text-micro text-on-surface-variant">
        {item.sender && <span className="truncate">{item.sender}</span>}
        {item.stream_title && (
          <>
            {item.sender && <span>·</span>}
            <span>{item.stream_title}</span>
          </>
        )}
        {topLabel && (
          <>
            <span>·</span>
            <span className="rounded bg-surface-container px-1.5 py-0.5 text-outline">
              {topLabel}
            </span>
          </>
        )}
        <span>·</span>
        <span>{formatRelativeTime(item.decided_at)}</span>
      </div>
      <div className="font-label text-micro text-outline">
        rule: {item.decided_by_rule}
      </div>
    </button>
  );
}

// ---- detail pane -------------------------------------------------------------

interface QuarantineDetailProps {
  ledgerId: number | null;
  onAdmit: (id: number) => void;
  onReject: (id: number, reason: string) => void;
}

function QuarantineDetailPane({ ledgerId, onAdmit, onReject }: QuarantineDetailProps) {
  const [rejectReason, setRejectReason] = useState<string>(REJECT_REASONS[0]!.value);
  const { data: item, isLoading, isError } = useQuarantineItem(ledgerId);

  if (!ledgerId) {
    return (
      <div className="flex h-full items-center justify-center p-6 font-body text-body-md text-on-surface-variant">
        Select an item to review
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

  if (isError || !item) {
    return (
      <div className="p-4 text-status-failed text-body">
        Failed to load quarantine item
      </div>
    );
  }

  const sortedScores = item.scores
    ? Object.entries(item.scores).sort((a, b) => b[1] - a[1])
    : [];

  return (
    <div className="flex h-full flex-col">
      <ScrollArea className="flex-1">
        <div className="space-y-6 p-6 pb-24">
          <header className="space-y-2">
            <h2 className="font-display text-2xl font-bold text-on-surface">
              {item.subject ?? item.external_id}
            </h2>
            {item.sender && (
              <p className="font-label text-body-sm text-on-surface-variant">
                From: <span className="font-mono">{item.sender}</span>
              </p>
            )}
            {item.stream_title && (
              <p className="font-label text-body-sm text-on-surface-variant">
                Stream: {item.stream_title}
              </p>
            )}
            <p className="font-label text-micro text-outline">
              {formatRelativeTime(item.decided_at)} · rule: {item.decided_by_rule}
            </p>
          </header>

          {item.labels.length > 0 && (
            <section>
              <h3 className="mb-2 font-label text-micro font-bold uppercase tracking-widest text-outline">
                Labels
              </h3>
              <div className="flex flex-wrap gap-2">
                {item.labels.map((label) => (
                  <span
                    key={label}
                    className="rounded-full border border-outline-variant bg-surface-container px-3 py-1 font-label text-micro text-on-surface-variant"
                  >
                    {label}
                  </span>
                ))}
              </div>
            </section>
          )}

          {sortedScores.length > 0 && (
            <section>
              <h3 className="mb-2 font-label text-micro font-bold uppercase tracking-widest text-outline">
                Classifier scores
              </h3>
              <dl className="space-y-1">
                {sortedScores.map(([label, score]) => (
                  <div key={label} className="flex items-center gap-3">
                    <dt className="w-28 shrink-0 font-label text-micro text-on-surface-variant">
                      {label}
                    </dt>
                    <div className="flex flex-1 items-center gap-2">
                      <div className="flex-1 overflow-hidden rounded-full bg-surface-container-high">
                        <div
                          className="h-1.5 rounded-full bg-secondary"
                          style={{ width: `${(score * 100).toFixed(1)}%` }}
                        />
                      </div>
                      <dd className="w-10 text-right font-mono font-label text-micro text-outline">
                        {(score * 100).toFixed(0)}%
                      </dd>
                    </div>
                  </div>
                ))}
              </dl>
            </section>
          )}

          {item.message_preview && (
            <section>
              <h3 className="mb-2 font-label text-micro font-bold uppercase tracking-widest text-outline">
                Message preview
              </h3>
              <div className="rounded-xl border border-outline-variant bg-surface-container-low p-4 font-body text-body-sm text-on-surface/80 whitespace-pre-wrap">
                {item.message_preview}
              </div>
            </section>
          )}

          <section>
            <h3 className="mb-2 font-label text-micro font-bold uppercase tracking-widest text-outline">
              Metadata
            </h3>
            <dl className="space-y-1 font-label text-caption">
              <div className="flex gap-2">
                <dt className="text-outline">id</dt>
                <dd className="font-mono">{item.ledger_id}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="text-outline">external_id</dt>
                <dd className="break-all font-mono text-micro">{item.external_id}</dd>
              </div>
            </dl>
          </section>
        </div>
      </ScrollArea>

      <div className="sticky bottom-0 flex flex-wrap items-center gap-2 border-t border-outline-variant bg-surface/95 p-4 backdrop-blur-md">
        <Button size="sm" onClick={() => onAdmit(item.ledger_id)}>
          Admit (a)
        </Button>
        <select
          className="rounded border border-outline-variant bg-surface px-2 py-1 font-label text-body-sm text-on-surface"
          value={rejectReason}
          onChange={(e) => setRejectReason(e.target.value)}
        >
          {REJECT_REASONS.map((r) => (
            <option key={r.value} value={r.value}>
              {r.label}
            </option>
          ))}
        </select>
        <Button
          size="sm"
          variant="destructive"
          onClick={() => onReject(item.ledger_id, rejectReason)}
        >
          Reject (r)
        </Button>
      </div>
    </div>
  );
}

// ---- page --------------------------------------------------------------------

export function QuarantinePage() {
  const navigate = useNavigate();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const { data, isLoading, isError, error } = useQuarantine();
  const admit = useAdmitQuarantined();
  const reject = useRejectQuarantined();
  const unreject = useUnrejectQuarantined();
  const [undo, setUndo] = useState<{ ledgerId: number; reason: string } | null>(null);

  const rejectItem = useCallback(
    (ledgerId: number, reason: string) => {
      reject.mutate(
        { ledgerId, reason },
        { onSuccess: () => setUndo({ ledgerId, reason }) },
      );
    },
    [reject],
  );

  const items = data?.items ?? [];

  const moveSelection = useCallback(
    (delta: number) => {
      if (items.length === 0) return;
      const idx = items.findIndex((i) => i.ledger_id === selectedId);
      const next = Math.max(0, Math.min(items.length - 1, idx + delta));
      setSelectedId(items[next]!.ledger_id);
    },
    [items, selectedId],
  );

  useKeyboardNav({
    onDown: () => moveSelection(1),
    onUp: () => moveSelection(-1),
    onAdmit: () => {
      if (selectedId !== null) admit.mutate(selectedId);
    },
    onReject: () => {
      if (selectedId !== null) rejectItem(selectedId, "spam");
    },
    onGoTo: (key) => {
      const routes: Record<string, string> = {
        i: "/",
        a: "/intelligence",
        l: "/library",
        g: "/graph",
        s: "/settings",
      };
      const to = routes[key];
      if (to) void navigate({ to });
    },
  });

  return (
    <AppShell title="Quarantine" detailMode="library" showDetail={false}>
      <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-outline-variant bg-surface/80 px-4 py-3 backdrop-blur-md">
        <Icon name="gpp_bad" className="text-base text-outline" />
        <span className="font-label text-body font-medium">
          {items.length > 0 ? `${items.length} held back` : "Quarantine"}
        </span>
      </div>

      <div className="flex min-h-0 flex-1">
        {/* List */}
        <div className="flex min-h-0 flex-1 flex-col border-r border-outline-variant">
          {isLoading && (
            <div className="space-y-2 p-3">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          )}

          {isError && (
            <div className="p-4 text-status-failed text-body">
              {(error as { message?: string })?.message ?? "Failed to load quarantine"}
            </div>
          )}

          {!isLoading && !isError && items.length === 0 && (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 p-8 text-center">
              <Icon name="gpp_bad" className="text-[40px] text-muted-foreground" />
              <p className="text-heading font-semibold">Nothing in quarantine</p>
              <p className="text-body text-muted-foreground">
                All held-back items have been reviewed.
              </p>
            </div>
          )}

          {!isLoading && !isError && items.length > 0 && (
            <div className="min-h-0 flex-1 bg-surface-container-lowest">
              <VirtualList
                items={items}
                estimateSize={80}
                getKey={(item) => String(item.ledger_id)}
                renderItem={(item) => (
                  <QuarantineRow
                    item={item}
                    selected={item.ledger_id === selectedId}
                    onClick={() => setSelectedId(item.ledger_id)}
                  />
                )}
              />
            </div>
          )}
        </div>

        {/* Detail */}
        <aside className="hidden shrink-0 border-l border-outline-variant bg-surface md:block md:w-[min(480px,45vw)]">
          <QuarantineDetailPane
            ledgerId={selectedId}
            onAdmit={(id) => admit.mutate(id)}
            onReject={(id, reason) => rejectItem(id, reason)}
          />
        </aside>
      </div>
      {undo && (
        <UndoToast
          key={undo.ledgerId}
          message="Rejected"
          onUndo={() => {
            const id = undo.ledgerId;
            setUndo(null);
            unreject.mutate(id);
          }}
          onDismiss={() => setUndo(null)}
        />
      )}
    </AppShell>
  );
}
