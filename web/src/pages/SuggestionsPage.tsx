import { useSearch } from "@tanstack/react-router";
import { AppShell } from "@/components/shell/AppShell";
import { Button } from "@/components/ui/button";
import { ConnectionCard } from "@/components/connections/ConnectionCard";
import { useConnections } from "@/data/hooks";
import { usePatchSearch } from "@/lib/navigation";

export function SuggestionsPage() {
  const search = useSearch({ strict: false }) as { state?: string; cursor?: string };
  const patch = usePatchSearch();
  const state = ["rejected", "deferred", "confirmed"].includes(search.state ?? "") ? search.state! : "open";
  const query = useConnections(state, search.cursor);
  return <AppShell title="Suggestions" detailMode="library" showDetail={false}><div data-suggestions-scroll className="min-h-0 flex-1 overflow-y-auto"><div className="mx-auto w-full min-w-0 max-w-6xl space-y-5 p-4 sm:p-6">
    <div className="flex flex-wrap gap-2" aria-label="Review status">{[["open", "To review"], ["confirmed", "Confirmed"], ["rejected", "Not related"], ["deferred", "Later"]].map(([value, text]) => <Button key={value} variant={state === value ? "default" : "outline"} aria-pressed={state === value} onClick={() => patch({ state: value, cursor: undefined })}>{text}</Button>)}</div>
    {query.isPending && <p role="status">Loading suggestions…</p>}
    {query.isError && <div role="alert"><p>Suggestions could not be loaded.</p><Button variant="outline" onClick={() => void query.refetch()}>Try again</Button></div>}
    {query.data && !query.data.enabled && <p>The related-document review group is not active yet.</p>}
    {query.data?.enabled && !query.data.items.length && <p>{state === "open" ? "No connections are waiting for review." : "No connections in this view."}</p>}
    {query.data?.items.map(item => <ConnectionCard key={item.id} connection={item} />)}
    <div className="flex flex-wrap gap-3">{search.cursor && <Button variant="ghost" onClick={() => patch({ cursor: undefined })}>Back to first suggestions</Button>}{query.data?.cursor && <Button variant="outline" onClick={() => patch({ cursor: query.data!.cursor! })}>More suggestions</Button>}</div>
  </div></div></AppShell>;
}
