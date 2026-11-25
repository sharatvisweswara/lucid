import { useRef, useState } from "react";
import { useDocumentUnderstanding, useReviewConnection } from "@/data/hooks";
import type { ConnectionAction, ConnectionParticipant, ConnectionReview, DocumentConnection } from "@/data/types";
import { Button } from "@/components/ui/button";

const fieldLabel = (value: string) => value.replaceAll(/[._/]/g, " ").replace(/^./, letter => letter.toUpperCase());
const reasons: Record<string, string> = {
  same_supported_scope: "Same merchant or provider",
  same_supported_reference: "Same reference",
  matching_item_details: "Matching item details",
  matching_reported_time: "Matching dates in the same role",
  different_reported_outcomes: "The sources report different outcomes. Compare the status and event details below.",
  reference_missing: "A reference is missing from one or both sources.",
};

function Original({ id }: { id: string }) {
  const query = useDocumentUnderstanding(id);
  if (query.isPending) return <p role="status">Loading original…</p>;
  if (query.isError || !query.data?.source) return <p role="alert">The original could not be opened. Try closing and reopening it.</p>;
  const source = query.data.source;
  return <div className="max-h-96 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-surface-container p-3 text-body-sm">
    <p className="font-semibold">{source.title}</p>
    {Object.entries(source.structured).map(([key, value]) => <p key={key}>{fieldLabel(key)}: {typeof value === "object" ? JSON.stringify(value) : String(value ?? "")}</p>)}
    {source.parts.map(part => <p key={part.id} className="mt-3">{part.text}</p>)}
  </div>;
}

function Participant({ item }: { item: ConnectionParticipant }) {
  const [original, setOriginal] = useState(false);
  return <section className="min-w-0 space-y-3 rounded-xl border border-outline-variant p-4">
    <h4 className="break-words font-semibold">{item.source_title}</h4>
    <dl className="space-y-2 text-body-sm">{Object.entries(item.details).filter(([, value]) => value !== null && (!Array.isArray(value) || value.length)).map(([key, value]) => <div key={key} className="min-w-0">
      <dt className="font-medium">{fieldLabel(key)}</dt><dd className="break-words">{Array.isArray(value) ? <ul className="space-y-2 border-l border-outline-variant pl-3">{value.map((child, index) => <li key={index}>{Object.entries(child).filter(([, value]) => value !== null).map(([name, text]) => <p key={name}>{fieldLabel(name)}: {text}</p>)}</li>)}</ul> : value}</dd>
    </div>)}</dl>
    {Object.values(item.detail_limits ?? {}).map((limit, index) => <p key={index} className="text-caption">Showing {limit.shown} of {limit.total} entries. Open the original for the rest.</p>)}
    {!!item.passages.length && <div className="space-y-2">{item.passages.filter((passage, index, all) => all.findIndex(other => other.text === passage.text) === index).map((passage, index) => <blockquote key={index} className="whitespace-pre-wrap break-words border-l-2 border-secondary/40 pl-3 text-body-sm">{passage.text}</blockquote>)}</div>}
    {!!item.saved_fields.length && <p className="text-caption text-on-surface-variant">Includes your saved details.</p>}
    <details onToggle={event => setOriginal(event.currentTarget.open)}><summary className="cursor-pointer text-body-sm underline">View original</summary>{original && <Original id={item.document_id} />}</details>
  </section>;
}

export function ConnectionCard({ connection }: { connection: DocumentConnection }) {
  const mutation = useReviewConnection();
  const retry = useRef<{ action: ConnectionAction; version: number; request: ConnectionReview } | null>(null);
  const act = (action: ConnectionAction) => {
    if (retry.current?.action !== action || retry.current.version !== connection.review_version) {
      retry.current = { action, version: connection.review_version, request: {
        action, review_version: connection.review_version, input_hash: connection.input_hash, idempotency_key: crypto.randomUUID(),
        ...(action === "defer" ? { defer_until: new Date(Date.now() + 7 * 86400000).toISOString() } : {}),
      } };
    }
    mutation.mutate({ id: connection.id, request: retry.current.request });
  };
  const automatic = connection.status === "confirmed" && connection.confirmation?.origin === "rule";
  const status = automatic ? "Confirmed automatically" : ({ suggested: "Suggested", confirmed: "Confirmed", needs_review: "Needs review", rejected: "Not related", deferred: "Later" } as const)[connection.status];
  const open = ["suggested", "needs_review"].includes(connection.status);
  return <article className="min-w-0 space-y-4 rounded-2xl border border-outline-variant bg-surface-container-low p-4 sm:p-5">
    <header className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">{connection.label}</h3><span className="rounded-full bg-surface-container px-3 py-1 text-caption">{status}</span></header>
    {automatic && connection.confirmation?.origin === "rule" && <p className="text-body-sm">Matched by your rule: {connection.confirmation.policy.label}.</p>}
    <ul className="flex flex-wrap gap-x-5 gap-y-2 text-body-sm">{connection.comparison.reasons.map(reason => <li key={reason}>{reasons[reason] ?? fieldLabel(reason)}</li>)}</ul>
    {connection.comparison.kind === "similarity" && <p className="text-body-sm">Suggested from matching details; there is no shared reference.</p>}
    {connection.comparison.missing.map(reason => <p key={reason} className="text-body-sm">{reasons[reason] ?? fieldLabel(reason)}</p>)}
    {connection.comparison.contradictions.map(reason => <p key={reason} className="rounded-lg bg-surface-container p-3 text-body-sm">{reasons[reason] ?? fieldLabel(reason)}</p>)}
    {connection.previous_decision && connection.status === "needs_review" && <p className="text-body-sm">The details changed since the previous review ({({ confirm: "confirmed", reject: "not related", defer: "saved for later", revoke: "undone", restore: "reopened" } as Record<string, string>)[connection.previous_decision.action] ?? "reviewed"}).</p>}
    {!connection.applicable && <p className="text-body-sm">The source or saved details changed. Check the latest analysis before reviewing this connection.</p>}
    <div className="grid min-w-0 gap-4 xl:grid-cols-2">{connection.participants.map(item => <Participant key={`${connection.id}:${item.role}`} item={item} />)}</div>
    <div className="flex flex-wrap gap-3">
      {open && <><Button disabled={!connection.applicable || mutation.isPending} onClick={() => act("confirm")}>Confirm connection</Button><Button variant="outline" disabled={!connection.applicable || mutation.isPending} onClick={() => act("reject")}>Not related</Button><Button variant="ghost" disabled={!connection.applicable || mutation.isPending} onClick={() => act("defer")}>Later · 7 days</Button></>}
      {connection.status === "confirmed" && <Button variant="outline" disabled={mutation.isPending} onClick={() => act("revoke")}>Undo connection</Button>}
      {["rejected", "deferred"].includes(connection.status) && <Button variant="outline" disabled={!connection.applicable || mutation.isPending} onClick={() => act("restore")}>Undo decision</Button>}
      {mutation.isPending && <p role="status" className="self-center text-body-sm">Saving decision…</p>}
    </div>
    {mutation.isError && <p role="alert" className="text-body-sm">{mutation.error.message || "The decision could not be saved. Reload and try again."}</p>}
  </article>;
}
