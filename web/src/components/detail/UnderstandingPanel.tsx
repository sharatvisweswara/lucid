import { useQuery } from "@tanstack/react-query";
import { dataClient } from "@/data";
import { useState } from "react";
import { UnderstandingEdits } from "./UnderstandingEdits";
import { categoryLabel } from "@/lib/understandingLabels";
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
    case "queue_unavailable":
      return "Analysis could not be queued. Check the worker in Activity and try again.";
    case "network_error":
      return "Could not reach the backend. Check the connection and try again.";
    default:
      return "Analysis could not be started. Try again.";
  }
}

function exclusionReason(code: string): string {
  return ({
    event_date_not_stated: "This date does not identify when this event happened.",
    amount_role_not_stated: "This amount is not identified as this kind of total.",
    amount_belongs_to_other_object: "This amount belongs to a different item.",
    source_identity_not_object_identity: "This identifies the source message, not the order.",
    status_not_asserted: "The source does not say this stage has happened.",
    hold_is_not_order: "A temporary hold is not a separate order.",
    non_travel_appointment: "This appointment is not a travel booking.",
    unspecified_items: "The source does not name these items.",
  } as Record<string, string>)[code] ?? "This detail was left out of the result.";
}

function Support({ anchor, data }: { anchor: SourceAnchor; data: DocumentUnderstanding }) {
  if (!anchor.part_id) {
    if (anchor.pointer === "/title") return <p className="text-body-sm">Source title: {data.source?.title}</p>;
    const key = anchor.pointer.split("/").at(-1)?.replaceAll("~1", "/").replaceAll("~0", "~") ?? "";
    const points = Array.from(String(data.source?.structured[key] ?? ""));
    return <p className="text-body-sm break-words">Source field: {label(key)} — {anchor.start !== undefined && anchor.end !== undefined
      ? <>{points.slice(0, anchor.start).join("")}<mark>{points.slice(anchor.start, anchor.end).join("")}</mark>{points.slice(anchor.end).join("")}</>
      : points.join("")}</p>;
  }
  const part = data.source?.parts.find((candidate) => candidate.id === anchor.part_id);
  if (!part) return <p>Source passage is unavailable.</p>;
  const sourcePoints = Array.from(part.text);
  const sourceSlice = (start: number, end: number) => sourcePoints.slice(start, end).join("");
  const start = anchor.start ?? 0;
  const end = anchor.end ?? start;
  return <blockquote className="whitespace-pre-wrap break-words border-l-2 border-secondary pl-3 text-body-sm">
    {!!anchor.pages?.length && <p className="text-caption">Page {anchor.pages.join(", ")}</p>}
    {sourceSlice(Math.max(0, start - 100), start)}
    <mark>{sourceSlice(start, end)}</mark>
    {sourceSlice(end, end + 150)}
  </blockquote>;
}

function ObjectCard({ object, data }: { object: ExtractedObject; data: DocumentUnderstanding }) {
  const [anchor, setAnchor] = useState<SourceAnchor | null>(null);
  const order = object.field_order ?? Object.keys(object.values);
  const fields = Object.entries(object.values)
    .filter(([key, value]) => key !== "evidence" && value !== null && (!Array.isArray(value) || value.length > 0))
    .sort(([a], [b]) => order.indexOf(a) - order.indexOf(b));
  return <article className="space-y-3 rounded-lg border border-outline-variant p-4">
    <p className="text-caption text-on-surface-variant">
      {object.origin === "user_assertion" ? "Your saved details" : object.origin === "provider" ? "Source fields" : object.origin === "provider_and_model" ? "Source fields and extracted information" : "Extracted from source"}
      {object.origin !== "user_assertion" && object.unsupported_fields.length > 0 ? " · Some values need review" : ""}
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
    {(!!Object.keys(object.excluded_fields ?? {}).length || !!object.excluded_children?.length) && <details>
      <summary className="cursor-pointer text-body-sm">Details left out</summary>
      <ul className="mt-2 space-y-3 text-body-sm">
        {Object.entries(object.excluded_fields ?? {}).map(([field, entry]) => <li key={field} className="break-words">
          <p>{label(field)}: {entry.value}</p><p>{exclusionReason(entry.code)}</p>
          {entry.support[0] && <button type="button" className="underline" onClick={() => setAnchor(entry.support[0])}>View source</button>}
        </li>)}
        {object.excluded_children?.map((entry, index) => <li key={index} className="break-words">
          <p>{Object.values(entry.values).filter(value => value !== null).join(" · ")}</p><p>{exclusionReason(entry.code)}</p>
        </li>)}
      </ul>
    </details>}
    {Object.entries(object.conflicts ?? {}).map(([key, conflict]) => <p key={key} className="text-body-sm">
      {label(key)} differs: source says {conflict.provider ?? "unspecified"}; extracted text says {conflict.model ?? "unspecified"}. Needs review.
    </p>)}
    {anchor && <div aria-live="polite"><Support anchor={anchor} data={data} /></div>}
  </article>;
}

type UnderstandingProps = { documentId: string; documentStatus?: string };

export function UnderstandingContent({ documentId, documentStatus }: UnderstandingProps) {
  const { data, isPending, isError } = useDocumentUnderstanding(documentId, documentStatus);
  const retry = useRetryUnderstanding(documentId);
  const [showModel, setShowModel] = useState(false);
  const [openEntitySource, setOpenEntitySource] = useState<string | null>(null);
  if (isPending) return <p role="status">Loading analysis…</p>;
  if (isError || !data) return <p role="alert">Analysis could not be loaded. Try opening this section again.</p>;
  const running = ["queued", "running"].includes(data.status);
  const awaitingCapture = data.status === "not_requested" && ["pending", "processing"].includes(documentStatus ?? "");
  const captureFailed = data.status === "not_requested" && documentStatus === "failed";
  const labels = Object.entries(data.report?.classification?.labels ?? {});
  const entries = Object.entries(data.report?.extraction ?? {}).filter(([key]) => !data.interpretation_id || data.report?.selected_classes?.includes(key));
  const classOrder = data.report?.selected_classes ?? entries.map(([key]) => key);
  entries.sort(([a, left], [b, right]) => Number(right.objects.length > 0) - Number(left.objects.length > 0)
    || classOrder.indexOf(a) - classOrder.indexOf(b));
  const status = ({ succeeded: "Analysis complete", queued: "Analysis queued", running: "Analyzing document",
    partial: "Analysis partly complete", failed: "Analysis could not finish", stale: "Analysis needs updating",
    cancelled: "Analysis stopped", interrupted: "Analysis was interrupted", not_requested: "Not analyzed yet" } as Record<string, string>)[data.status] ?? label(data.status);
  return <div className="space-y-4 pt-4">
    <p role="status">{captureFailed ? "Understanding needs a successful capture." : awaitingCapture ? "Understanding starts after capture finishes." : status}{running ? " — you can continue using the library." : ""}</p>
    {labels.length > 0 && <div className="flex flex-wrap gap-2">
      {labels.filter(([key, entry]) => data.interpretation_id ? data.report?.selected_classes?.includes(key) : entry.decision === "selected").map(([key]) =>
        <span key={key} className="rounded-full bg-surface-container px-3 py-1 text-caption">{categoryLabel(key)}</span>)}
    </div>}
    <UnderstandingEdits data={data} documentId={documentId} />
    {data.interpretation_id && <details onToggle={event => setShowModel(event.currentTarget.open)}><summary className="cursor-pointer text-body-sm">Model results</summary>{showModel && <ModelResults documentId={documentId} data={data} />}</details>}
    {data.summary_stale && <p className="text-body-sm">The summary needs updating to include your changes. <button className="underline" disabled={running || retry.isPending} onClick={() => retry.mutate("summary")}>Refresh summary</button></p>}
    {entries.map(([name, result]) => <section key={name} className="space-y-3">
      <h4 className="font-semibold">{categoryLabel(name)}</h4>
      {result.empty && <p className="text-body-sm">No matching objects found in the captured content.</p>}
      {result.status !== "succeeded" && <p className="text-body-sm">{label(result.status)} — results may be incomplete.</p>}
      {result.objects.map((object, index) =>
        <ObjectCard key={`${data.evidence_generation}:${data.attempt}:${name}:${index}`} object={object} data={data} />)}
      {!!result.rejected_objects?.length && <details>
        <summary className="cursor-pointer text-body-sm">Other details left out ({result.rejected_objects.length})</summary>
        <div className="mt-3 space-y-3">{result.rejected_objects.map((object, index) => <div key={index}>
          <p className="mb-2 text-body-sm">{exclusionReason(object.rejection_code ?? "")}</p>
          {typeof object.values.evidence === "string" && <p className="mb-2 break-words text-body-sm">Extracted note: {object.values.evidence}</p>}
          <ObjectCard object={object} data={data} />
        </div>)}</div>
      </details>}
    </section>)}
    {data.report?.summary?.partial && <p className="text-body-sm">The summary covers only part of the source.</p>}
    {data.report?.entities && <section aria-label="Named entities" className="space-y-3">
      <h3 className="font-semibold">Named entities</h3>
      {data.report.entities.status !== "succeeded" && <p role="status" className="text-body-sm">Entity analysis is partial. Some passages or candidates may be missing.</p>}
      {data.report.entities.retained_previous && <p className="text-body-sm">Showing the last validated names while the latest attempt needs a retry.</p>}
      {data.report.entities.coverage.candidate_limit_reached && <p className="text-body-sm">Showing a selection of names.</p>}
      {!data.report.entities.mentions.length && <p className="text-body-sm">{data.report.entities.status === "succeeded" ? "No validated named entities found." : "No validated entities are available yet."}</p>}
      {data.report.entities.mentions.map((mention, index) => <article key={`${mention.name}-${index}`} className="rounded-xl border border-outline-variant p-3">
        <p className="font-medium break-words">{mention.name} <span className="font-normal text-body-sm">· {label(mention.type)}{mention.role ? ` · ${label(mention.role)}` : ""}</span></p>
        <p className="text-caption">{mention.identity?.status === "curated" ? "Curated identity" : "Identity within this document"}</p>
        <blockquote className="mt-2 whitespace-pre-wrap break-words text-body-sm">{mention.evidence}</blockquote>
        {!!mention.support?.length && <details open={openEntitySource === `${documentId}:${index}`} onToggle={(event) => {
          const key = `${documentId}:${index}`;
          const opened = event.currentTarget.open;
          setOpenEntitySource((previous) => opened ? key : previous === key ? null : previous);
        }}><summary className="cursor-pointer text-body-sm">View original passage</summary>{openEntitySource === `${documentId}:${index}` && mention.support.map((anchor, key) => <Support key={key} anchor={anchor} data={data} />)}</details>}
      </article>)}
      {!!data.report.entities.rejected.length && <details>
        <summary className="cursor-pointer text-body-sm">Filtered candidates ({data.report.entities.rejected.length})</summary>
        <ul className="space-y-1 text-body-sm">{data.report.entities.rejected.map((candidate, index) => <li key={index} className="break-words">{candidate.name ?? "Invalid candidate"} · {label(candidate.reason)}</li>)}</ul>
      </details>}
    </section>}
    {!awaitingCapture && !captureFailed && <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
      <button type="button" disabled={running || retry.isPending} onClick={() => retry.mutate("all")}
      className="rounded-lg border border-outline-variant px-3 py-2 text-body-sm disabled:opacity-50">
      {retry.isPending ? "Queuing…" : data.run_id ? "Retry analysis" : "Analyze document"}
      </button>
      {documentStatus !== "failed" && <button type="button" disabled={running || retry.isPending} className="py-2 text-body-sm underline disabled:opacity-50" onClick={() => retry.mutate("entities")}>Analyze entities only</button>}
    </div>}
    {documentStatus !== "failed" && data.report?.classification && <div className="flex flex-wrap items-center gap-x-4 gap-y-3 text-body-sm">
      <button type="button" className="underline disabled:opacity-50" disabled={running || retry.isPending}
        onClick={() => retry.mutate("extraction")}>Retry extraction only</button>
      <button type="button" className="underline disabled:opacity-50" disabled={running || retry.isPending}
        onClick={() => retry.mutate("summary")}>Retry summary only</button>
    </div>}
    {retry.isError && <p role="alert">{retryError(retry.error)}</p>}
  </div>;
}

export function UnderstandingPanel({ documentId, documentStatus }: UnderstandingProps) {
  const [open, setOpen] = useState(false);
  return <details className="rounded-2xl border border-outline-variant bg-surface-container-low p-5"
    onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer font-semibold">Document understanding</summary>
    {open && <UnderstandingContent documentId={documentId} documentStatus={documentStatus} />}
  </details>;
}

function ModelResults({ documentId, data }: { documentId: string; data: DocumentUnderstanding }) {
  const query = useQuery({ queryKey: ["document", documentId, "model-results", data.interpretation_id], queryFn: () => dataClient.getDocumentUnderstanding(documentId, true) });
  if (query.isPending) return <p>Loading model results…</p>;
  if (query.isError) return <p role="alert">Model results could not be loaded.</p>;
  const report = query.data.model_report;
  return <div className="mt-3 space-y-3"><p className="text-body-sm">Categories: {report?.selected_classes?.map(categoryLabel).join(", ") || "None"}</p>
    {Object.entries(report?.extraction ?? {}).map(([key, result]) => <section key={key} className="space-y-3"><h4>{categoryLabel(key)}</h4>{result.objects.map((object, index) => <ObjectCard key={index} data={data} object={object} />)}</section>)}
    {report?.entities?.mentions.map((mention, index) => <p key={index}>{mention.name} · {label(mention.type)}</p>)}
  </div>;
}
