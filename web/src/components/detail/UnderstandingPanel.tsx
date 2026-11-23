import { useState } from "react";
import { useDocumentUnderstanding, useRetryUnderstanding } from "@/data/hooks";
import type { DocumentUnderstanding, ExtractedObject, SourceAnchor } from "@/data/types";

function label(value: string): string {
  return value.replaceAll(/[._]/g, " ").replace(/^./, (letter) => letter.toUpperCase());
}

function retryError(error: unknown): string {
  const code = error && typeof error === "object" && "code" in error ? error.code : null;
  switch (code) {
    case "source_unavailable":
    case "missing_evidence":
      return "The original source content is not available for this document. Reimport it to analyze it.";
    case "source_processing":
      return "This document is still processing. Try analysis when processing has finished.";
    case "source_changed":
      return "The source changed while preparing analysis. Try again.";
    case "stage_inputs_unavailable":
      return "Run the full analysis before retrying this stage.";
    case "disabled":
      return "Document understanding is not enabled on this backend.";
    case "queue_unavailable":
      return "Analysis could not be queued. Check the worker in Activity and try again.";
    case "network_error":
      return "Could not reach the backend. Check the connection and try again.";
    default:
      return "Analysis could not be started. Try again.";
  }
}

function Support({ anchor, data }: { anchor: SourceAnchor; data: DocumentUnderstanding }) {
  if (!anchor.part_id) {
    const key = anchor.pointer.split("/").at(-1)?.replaceAll("~1", "/").replaceAll("~0", "~") ?? "";
    return <p className="text-body-sm">Source field: {label(key)} — {String(data.source?.structured[key] ?? "")}</p>;
  }
  const part = data.source?.parts.find((candidate) => candidate.id === anchor.part_id);
  if (!part) return <p>Source passage is unavailable.</p>;
  const start = anchor.start ?? 0;
  const end = anchor.end ?? start;
  return <blockquote className="whitespace-pre-wrap break-words border-l-2 border-secondary pl-3 text-body-sm">
    {!!anchor.pages?.length && <p className="text-caption">Page {anchor.pages.join(", ")}</p>}
    {part.text.slice(Math.max(0, start - 100), start)}
    <mark>{part.text.slice(start, end)}</mark>
    {part.text.slice(end, end + 150)}
  </blockquote>;
}

function ObjectCard({ object, data }: { object: ExtractedObject; data: DocumentUnderstanding }) {
  const [anchor, setAnchor] = useState<SourceAnchor | null>(null);
  const order = object.field_order ?? Object.keys(object.values);
  const fields = Object.entries(object.values)
    .filter(([key, value]) => key !== "evidence" && value !== null)
    .sort(([a], [b]) => order.indexOf(a) - order.indexOf(b));
  return <article className="space-y-3 rounded-lg border border-outline-variant p-4">
    <p className="text-caption text-on-surface-variant">
      {object.origin === "provider" ? "Source fields" : object.origin === "provider_and_model" ? "Source fields and extracted information" : "Extracted from source"}
      {object.unsupported_fields.length > 0 ? " · Some values need review" : ""}
    </p>
    {!!object.missing_identity?.length && <p className="text-body-sm text-on-surface-variant">Missing information: {object.missing_identity.map(label).join(", ")}.</p>}
    <dl className="space-y-2">
      {fields.map(([key, value]) =>
        <div key={key}>
          <dt className="font-semibold text-body-sm">{label(key)}</dt>
          <dd className="break-words text-body-sm">
            {Array.isArray(value) ? <ul className="space-y-2 pl-3">
              {value.map((child, index) => <li key={index} className="border-l border-outline-variant pl-3">
                {Object.entries(child).filter(([, field]) => field !== null).map(([field, content]) =>
                  <div key={field}>{label(field)}: {content} {object.support[`${key}/${index}/${field}`]?.[0] &&
                    <button type="button" className="underline" onClick={() => setAnchor(object.support[`${key}/${index}/${field}`][0])}>View source</button>}</div>)}
              </li>)}
            </ul> : <>{value} {object.support[key]?.[0] && <button type="button" className="underline" onClick={() => setAnchor(object.support[key][0])}>View source</button>}</>}
          </dd>
        </div>)}
    </dl>
    {Object.entries(object.conflicts ?? {}).map(([key, conflict]) => <p key={key} className="text-body-sm">
      {label(key)} differs: source says {conflict.provider ?? "unspecified"}; extracted text says {conflict.model ?? "unspecified"}. Needs review.
    </p>)}
    {anchor && <div aria-live="polite"><Support anchor={anchor} data={data} /></div>}
  </article>;
}

export function UnderstandingContent({ documentId }: { documentId: string }) {
  const { data, isPending, isError } = useDocumentUnderstanding(documentId);
  const retry = useRetryUnderstanding(documentId);
  if (isPending) return <p role="status">Loading analysis…</p>;
  if (isError || !data) return <p role="alert">Analysis could not be loaded. Try opening this section again.</p>;
  if (!data.enabled && !data.report) return <p>Document understanding is not enabled on this backend.</p>;
  const running = ["queued", "running"].includes(data.status);
  const labels = Object.entries(data.report?.classification?.labels ?? {});
  const entries = Object.entries(data.report?.extraction ?? {});
  const classOrder = data.report?.selected_classes ?? entries.map(([key]) => key);
  entries.sort(([a, left], [b, right]) => Number(right.objects.length > 0) - Number(left.objects.length > 0)
    || classOrder.indexOf(a) - classOrder.indexOf(b));
  const status = ({ succeeded: "Analysis complete", queued: "Analysis queued", running: "Analyzing document",
    partial: "Analysis partly complete", failed: "Analysis could not finish", stale: "Analysis needs updating",
    cancelled: "Analysis stopped", interrupted: "Analysis was interrupted", not_requested: "Not analyzed yet" } as Record<string, string>)[data.status] ?? label(data.status);
  return <div className="space-y-4 pt-4">
    <p role="status">{status}{running ? " — you can continue using the library." : ""}</p>
    {labels.length > 0 && <div className="flex flex-wrap gap-2">
      {labels.filter(([, entry]) => entry.decision === "selected").map(([key]) =>
        <span key={key} className="rounded-full bg-surface-container px-3 py-1 text-caption">{label(key)}</span>)}
    </div>}
    <p className="text-body-sm text-on-surface-variant">These are claims from this source. They do not confirm connections to other documents.</p>
    {entries.map(([name, result]) => <section key={name} className="space-y-3">
      <h4 className="font-semibold">{label(name)}</h4>
      {result.empty && <p className="text-body-sm">No matching objects found in the captured content.</p>}
      {result.status !== "succeeded" && <p className="text-body-sm">{label(result.status)} — results may be incomplete.</p>}
      {result.objects.map((object, index) =>
        <ObjectCard key={`${data.evidence_generation}:${data.attempt}:${name}:${index}`} object={object} data={data} />)}
    </section>)}
    {data.report?.summary?.partial && <p className="text-body-sm">The summary covers only part of the source.</p>}
    <details className="text-body-sm">
      <summary className="cursor-pointer">Classification details</summary>
      <p>Probabilities describe model judgments, not verified certainty. Combined window scores are not calibrated.</p>
      <ul>{labels.map(([key, entry]) => <li key={key}>{label(key)}: {entry.probability === null ? "Unavailable" : entry.probability.toFixed(3)} · cutoff {entry.cutoff}{entry.declared ? " · source-declared type" : ""}</li>)}</ul>
      {data.report?.classifier && <p>Classifier context: {data.report.classifier.context.toLocaleString()} tokens</p>}
      {!!data.source && <ul>{Object.entries(data.source.coverage).map(([key, value]) =>
        <li key={key}>{label(key)}: {value === null ? "Unknown" : String(value)}</li>)}</ul>}
    </details>
    {data.enabled && <button type="button" disabled={running || retry.isPending} onClick={() => retry.mutate("all")}
      className="rounded-lg border border-outline-variant px-3 py-2 text-body-sm disabled:opacity-50">
      {retry.isPending ? "Queuing…" : data.run_id ? "Retry analysis" : "Analyze document"}
    </button>}
    {data.enabled && data.report?.classification && <div className="flex flex-wrap gap-3 text-body-sm">
      <button type="button" className="underline disabled:opacity-50" disabled={running || retry.isPending}
        onClick={() => retry.mutate("extraction")}>Retry extraction only</button>
      <button type="button" className="underline disabled:opacity-50" disabled={running || retry.isPending}
        onClick={() => retry.mutate("summary")}>Retry summary only</button>
    </div>}
    {retry.isError && <p role="alert">{retryError(retry.error)}</p>}
  </div>;
}

export function UnderstandingPanel({ documentId }: { documentId: string }) {
  const [open, setOpen] = useState(false);
  return <details className="rounded-2xl border border-outline-variant bg-surface-container-low p-5"
    onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer font-semibold">Document understanding</summary>
    {open && <UnderstandingContent documentId={documentId} />}
  </details>;
}
