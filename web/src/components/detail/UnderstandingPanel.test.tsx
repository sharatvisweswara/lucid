// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DocumentUnderstanding } from "@/data/types";
import { UnderstandingContent, UnderstandingPanel } from "./UnderstandingPanel";

const mocks = vi.hoisted(() => ({ query: vi.fn(), retry: vi.fn(), failure: null as { code: string } | null }));
vi.mock("@/data/hooks", () => ({
  useDocumentUnderstanding: mocks.query,
  useRetryUnderstanding: () => ({ mutate: mocks.retry, isPending: false, isError: !!mocks.failure, error: mocks.failure }),
}));
(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root;
let container: HTMLDivElement;

function data(): DocumentUnderstanding {
  return {
    enabled: true, evidence_generation: "generation", run_id: "run", status: "succeeded", attempt: 1,
    source: { title: "Orders", structured: {}, coverage: {}, parts: [{
      id: "body", text: "Order 001 contains Mug. Order 002 contains Cable.", author: null, timestamp: null,
    }] },
    report: {
      classifier: { model: "lucid-tev-8k", context: 8192 },
      classification: { status: "succeeded", labels: {
        "commerce.order": { probability: 0.91, cutoff: 0.5, declared: false, decision: "selected", aggregation: "native" },
      } },
      extraction: { "commerce.order": { status: "succeeded", empty: false, source_objects: [], objects: [
        { values: { order_id: "001", items: [{ name: "Mug" }] }, origin: "model",
          trust: "source_claim_unconfirmed", support: { order_id: [{ part_id: "body", pointer: "/body", start: 6, end: 9 }] },
          unsupported_fields: [], quote_supported: true, binding_verified: false },
        { values: { order_id: "002", items: [{ name: "Cable" }] }, origin: "model",
          trust: "source_claim_unconfirmed", support: {}, unsupported_fields: [], quote_supported: true, binding_verified: false },
      ] } },
    },
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.failure = null;
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  mocks.query.mockReturnValue({ data: data(), isPending: false, isError: false });
});
afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
});

describe("Document understanding", () => {
  it("keeps orders and their items grouped and displays supporting source on request", async () => {
    await act(async () => root.render(<UnderstandingContent documentId="doc" />));
    const cards = container.querySelectorAll("article");
    expect(cards).toHaveLength(2);
    expect(cards[0].textContent).toContain("001");
    expect(cards[0].textContent).toContain("Mug");
    expect(cards[0].textContent).not.toContain("Cable");
    expect(cards[1].textContent).toContain("Cable");
    await act(async () => (cards[0].querySelector("button") as HTMLButtonElement).click());
    expect(container.querySelector("mark")?.textContent).toBe("001");
    expect(container.querySelector("blockquote")?.textContent).toContain("Order 001 contains Mug");
    expect(container.textContent).not.toContain("do not confirm connections");
    expect(container.textContent).not.toContain("Classification details");
  });

  it("distinguishes a completed empty extraction from a failed extraction", async () => {
    const value = data();
    value.report!.extraction!["commerce.order"] = { status: "succeeded", empty: true, objects: [], source_objects: [] };
    mocks.query.mockReturnValue({ data: value });
    await act(async () => root.render(<UnderstandingContent documentId="doc" />));
    expect(container.textContent).toContain("No matching objects found");
    value.report!.extraction!["commerce.order"] = { status: "failed", empty: false, objects: [], source_objects: [] };
    await act(async () => root.render(<UnderstandingContent documentId="doc" />));
    expect(container.textContent).not.toContain("No matching objects found");
    expect(container.textContent).toContain("results may be incomplete");
  });

  it("does not fetch understanding until its section is expanded", async () => {
    await act(async () => root.render(<UnderstandingPanel documentId="doc" documentStatus="processing" />));
    expect(mocks.query).not.toHaveBeenCalled();
    await act(async () => {
      const details = container.querySelector("details")!;
      details.open = true;
      details.dispatchEvent(new Event("toggle"));
    });
    expect(mocks.query).toHaveBeenCalledWith("doc", "processing");
  });

  it("queues only analysis on retry and disables the control while running", async () => {
    await act(async () => root.render(<UnderstandingContent documentId="doc" />));
    await act(async () => (Array.from(container.querySelectorAll("button")).find((button) => button.textContent === "Retry analysis")!).click());
    expect(mocks.retry).toHaveBeenCalledOnce();
    mocks.query.mockReturnValue({ data: { ...data(), status: "running" } });
    await act(async () => root.render(<UnderstandingContent documentId="doc" />));
    expect(container.querySelector("button:disabled")).not.toBeNull();
  });

  it.each([
    ["source_unavailable", "original source content is not available"],
    ["source_processing", "still processing"],
    ["stage_inputs_unavailable", "Run the full analysis"],
    ["queue_unavailable", "Check the worker in Activity"],
    ["network_error", "Could not reach the backend"],
  ])("explains %s without disguising it as backend unavailability", async (code, message) => {
    mocks.failure = { code };
    await act(async () => root.render(<UnderstandingContent documentId="doc" />));
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(message);
    expect(container.textContent).not.toContain("Check backend availability");
  });
  it("shows source-local names, filtered candidates and an independent entity retry", async () => {
    const value = data();
    value.report!.entities = { status: "succeeded", coverage: { complete: true, candidate_limit_reached: true },
      mentions: [{ name: "Acme", type: "organization", role: "sender", evidence: "Acme sent it.", identity: { status: "document_local", entity_id: 7 } }],
      rejected: [{ name: "u001", reason: "unsupported_evidence" }] };
    mocks.query.mockReturnValue({ data: value });
    await act(async () => root.render(<UnderstandingContent documentId="doc" />));
    const section = container.querySelector('[aria-label="Named entities"]')!;
    expect(section.querySelector("article")!.textContent).toContain("Acme");
    expect(section.querySelector("article")!.textContent).not.toContain("u001");
    expect(section.textContent).toContain("Identity within this document");
    expect(section.textContent).toContain("Showing a selection of names");
    const button = [...container.querySelectorAll("button")].find((x) => x.textContent === "Analyze entities only")!;
    await act(async () => button.click());
    expect(mocks.retry).toHaveBeenCalledWith("entities");
  });

  it("lazily renders original evidence using Unicode code-point offsets", async () => {
    const value = data();
    value.source!.parts[0].text = "🙂 Acme delivered.";
    value.report!.entities = { status: "succeeded", coverage: { complete: true },
      mentions: [{ name: "Acme", type: "organization", role: null, evidence: "Acme delivered.", identity: { status: "document_local" }, support: [{ part_id: "body", pointer: "/body", start: 2, end: 6 }] }], rejected: [] };
    mocks.query.mockReturnValue({ data: value });
    await act(async () => root.render(<UnderstandingContent documentId="doc" />));
    const section = container.querySelector('[aria-label="Named entities"]')!;
    expect(section.querySelector("mark")).toBeNull();
    const disclosure = section.querySelector("details")!;
    await act(async () => { disclosure.open = true; disclosure.dispatchEvent(new Event("toggle")); });
    expect(section.querySelector("mark")!.textContent).toBe("Acme");
  });

});

it("retains excluded dates for inspection without presenting them as an order date", async () => {
  const value = data();
  const object = value.report!.extraction!["commerce.order"].objects[0];
  object.values.order_date = null;
  object.excluded_fields = { order_date: { value: "November 24", code: "event_date_not_stated", support: [] } };
  mocks.query.mockReturnValue({ data: value });
  await act(async () => root.render(<UnderstandingContent documentId="doc" />));
  const details = Array.from(container.querySelectorAll("details")).find(item => item.querySelector("summary")?.textContent === "Details left out")!;
  expect(details).toBeDefined();
  expect(details.textContent).toContain("Order date: November 24");
  expect(details.textContent).toContain("does not identify when this event happened");
  expect(container.querySelector("dl")!.textContent).not.toContain("Order date");
});

it("highlights the exact Unicode name inside a structured source field", async () => {
  const value = data();
  value.source!.structured = { from: '"東京 Shop" <orders@example.test>' };
  value.report!.extraction!["commerce.order"].objects[0].support.order_id = [{ pointer: "/structured/from", start: 1, end: 8 }];
  mocks.query.mockReturnValue({ data: value });
  await act(async () => root.render(<UnderstandingContent documentId="doc" />));
  await act(async () => Array.from(container.querySelectorAll("button")).find(button => button.textContent === "View source")!.click());
  expect(container.querySelector("mark")?.textContent).toBe("東京 Shop");
  expect(container.querySelector('[aria-live="polite"]')?.textContent).toContain("orders@example.test");
});

it("keeps a rejected hold separate from the actual order cards", async () => {
  const value = data();
  const result = value.report!.extraction!["commerce.order"];
  result.rejected_objects = [{ ...result.objects[1], values: { authorization_hold: "$15.00" }, rejection_code: "hold_is_not_order" }];
  mocks.query.mockReturnValue({ data: value });
  await act(async () => root.render(<UnderstandingContent documentId="doc" />));
  const details = Array.from(container.querySelectorAll("details")).find(item => item.querySelector("summary")?.textContent?.startsWith("Other details left out"))!;
  expect(details.textContent).toContain("temporary hold is not a separate order");
  expect(details.textContent).toContain("$15.00");
  expect(result.objects).toHaveLength(2);
});
