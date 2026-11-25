import { useState } from "react";
import { Button } from "@/components/ui/button";
import { useCapabilities, useDocumentConnections, useRefreshConnections } from "@/data/hooks";
import type { DocumentConnection } from "@/data/types";
import { ConnectionCard } from "./ConnectionCard";

function SourceUpdates({ connections }: { connections: DocumentConnection[] }) {
  const sources = new Map(connections.filter(item => item.status === "confirmed").flatMap(item => item.participants).map(item => [item.object_key, item]));
  if (!sources.size) return null;
  return <section className="space-y-3" aria-label="Source updates"><h4 className="font-semibold">Source updates</h4>
    <p className="text-body-sm text-on-surface-variant">Ordered by when the sources were added to Hermione.</p>
    <ol className="space-y-4 border-l-2 border-outline-variant pl-4">{Array.from(sources.values()).sort((a, b) => a.observed_at.localeCompare(b.observed_at)).map(item => <li key={item.object_key} className="space-y-1 text-body-sm">
      <p className="break-words font-medium">{item.source_title}</p>
      {item.event.status && <p>{item.saved_fields.includes("status") ? "Saved status" : "Reported status"}: {item.event.status}</p>}
      {item.event.times.map(time => <p key={time.role} className="break-words">{item.saved_fields.includes(time.role) ? "Saved " : "Reported "}{time.role.replaceAll("_", " ")}: {time.value}</p>)}
      <p className="text-caption text-on-surface-variant">Added to Hermione {new Date(item.observed_at).toLocaleString()}</p>
    </li>)}</ol>
  </section>;
}

export function RelatedDocumentsCard({ documentId }: { documentId: string }) {
  const { data } = useCapabilities();
  if (!data?.associations) return null;
  return <EnabledRelated key={documentId} documentId={documentId} />;
}

function EnabledRelated({ documentId }: { documentId: string }) {
  const [cursor, setCursor] = useState<string | undefined>();
  const query = useDocumentConnections(documentId, cursor);
  const refresh = useRefreshConnections(documentId);
  const coverage = query.data?.coverage;
  return <section className="min-w-0 space-y-4 rounded-2xl border border-outline-variant bg-surface-container-low p-4 sm:p-5" aria-label="Related documents">
    <header className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">Related documents</h3>
      {query.data?.in_cohort && <Button variant="outline" size="sm" disabled={refresh.isPending} onClick={() => refresh.mutate()}>Check for connections</Button>}
    </header>
    {query.isPending && <p role="status">Loading related documents…</p>}
    {query.isError && <div role="alert"><p>Related documents could not be loaded.</p><Button variant="ghost" onClick={() => void query.refetch()}>Try again</Button></div>}
    {!!coverage?.pending && <p role="status" className="text-body-sm">Connection checks are pending. You can continue using the library.</p>}
    {coverage?.status === "needs_analysis" && <p className="text-body-sm">Analyze this document before checking for connections.</p>}
    {!!coverage?.missing_scope && <p className="text-body-sm">{coverage.missing_scope} {coverage.missing_scope === 1 ? "item has" : "items have"} no merchant or provider to match against.</p>}
    {!!coverage?.ambiguous_identity && <p className="text-body-sm">Some entries could not be distinguished from each other. Review their details before matching.</p>}
    {!!coverage?.stale_classes && <p className="text-body-sm">The analysis needs updating before these entries can be matched.</p>}
    {coverage?.candidate_limit && <p className="text-body-sm">Only part of the available matches has been checked so far.</p>}
    {coverage?.pilot_limit && <p className="text-body-sm">This pilot reached its suggestion limit. Review the current suggestions before expanding it.</p>}
    {query.data && !query.data.in_cohort && <p className="text-body-sm">This document is outside the current review group.</p>}
    {query.data?.in_cohort && !query.data.items.length && !coverage?.pending && <p className="text-body-sm">No connections to review for this document.</p>}
    {query.data?.items.map(item => <ConnectionCard key={item.id} connection={item} />)}
    {query.data && <SourceUpdates connections={query.data.items} />}
    <div className="flex flex-wrap gap-3">{cursor && <Button variant="ghost" onClick={() => setCursor(undefined)}>Back to first connections</Button>}{query.data?.cursor && <Button variant="outline" onClick={() => setCursor(query.data!.cursor!)}>More connections</Button>}</div>
    {refresh.isError && <p role="alert" className="text-body-sm">{refresh.error.message || "The check could not be started. Try again."}</p>}
  </section>;
}
