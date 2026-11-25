// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { DocumentUnderstanding } from "@/data/types";
import { UnderstandingEdits } from "./UnderstandingEdits";

const mocks = vi.hoisted(() => ({ mutate: vi.fn(), error: null as Error | null }));
vi.mock("@/data/hooks", () => ({ useCorrectUnderstanding: () => ({ mutate: mocks.mutate, isPending: false, isError: !!mocks.error, error: mocks.error, reset: vi.fn() }) }));
(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root;
let container: HTMLDivElement;
function data(): DocumentUnderstanding {
  return { enabled: true, evidence_generation: "source", interpretation_id: "revision", correction_version: 2, run_id: "run", attempt: 1, status: "succeeded",
    classes: [{ id: "finance", fields: [], children: null, child_fields: [] }, { id: "travel.reservation", fields: ["provider"], children: null, child_fields: [] }, { id: "commerce.order", fields: ["merchant", "order_id", "total"], children: "items", child_fields: ["name", "quantity"] }],
    source: { title: "Original title", structured: { sender: "Store" }, coverage: {}, parts: [{ id: "body", text: "Original order AA includes Mug and Book", author: null, timestamp: null }] },
    report: { selected_classes: ["commerce.order"], extraction: { "commerce.order": { status: "succeeded", empty: false, source_objects: [], objects: [
      { object_id: "one", values: { merchant: "Store", order_id: "AA", total: "24.00", items: [{ name: "Mug", quantity: "1" }] }, origin: "model", trust: "source_claim_unconfirmed", support: {}, unsupported_fields: [], quote_supported: false, binding_verified: false },
      { object_id: "two", values: { merchant: "Store", order_id: "BB", total: null, items: [{ name: "Book", quantity: "2" }] }, origin: "model", trust: "source_claim_unconfirmed", support: {}, unsupported_fields: [], quote_supported: false, binding_verified: false },
    ] } } }, edits: [] };
}
const click = async (text: string) => { const target = Array.from(container.querySelectorAll("button")).find(button => button.textContent === text); expect(target).toBeTruthy(); await act(async () => target!.click()); };
const change = async (label: string, value: string) => { const input = container.querySelector(`[aria-label="${label}"]`) as HTMLInputElement; expect(input).toBeTruthy(); await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true })); }); };
beforeEach(async () => { mocks.error = null; mocks.mutate.mockReset(); container = document.createElement("div"); document.body.append(container); root = createRoot(container); await act(async () => root.render(<UnderstandingEdits data={data()} documentId="doc" />)); });
afterEach(async () => { await act(async () => root.unmount()); container.remove(); });

it("saves independent category changes, including all negative, without inference", async () => {
  await click("Edit categories");
  const checked = container.querySelector("input:checked") as HTMLInputElement;
  await act(async () => checked.click());
  await click("Save changes");
  expect(mocks.mutate.mock.calls[0][0]).toMatchObject({ interpretation_id: "revision", correction_version: 2, extract_added: false, operations: [{ kind: "categories", values: { "commerce.order": false } }] });
});

it("offers explicit extraction only for an added extractable class", async () => {
  await click("Edit categories");
  const checks = container.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
  await act(async () => checks[1].click());
  await click("Save and extract details");
  expect(mocks.mutate.mock.calls[0][0]).toMatchObject({ extract_added: true, operations: [{ values: { "travel.reservation": true } }] });
});

it("shows original content and saves a cleared field as null", async () => {
  await click("Edit order details");
  expect(container.textContent).toContain("Original order AA includes Mug and Book");
  await change("Total 1", "");
  await click("Save changes");
  expect(mocks.mutate.mock.calls[0][0].operations).toEqual([expect.objectContaining({ kind: "set", target_id: "one", values: expect.objectContaining({ total: null }) })]);
});

it("moves a child in one atomic save, keeping parent fields intact", async () => {
  await click("Edit order details");
  const select = container.querySelector<HTMLSelectElement>('[aria-label="Move entry 1.1"]')!;
  await act(async () => { select.value = "two"; select.dispatchEvent(new Event("change", { bubbles: true })); });
  await click("Save changes");
  const operations = mocks.mutate.mock.calls[0][0].operations;
  expect(operations).toHaveLength(2);
  expect(operations[0]).toMatchObject({ target_id: "one", values: { items: [] } });
  expect(operations[1].values.items.map((entry: { name: string }) => entry.name)).toEqual(["Book", "Mug"]);
});

it("retains a draft and reuses its idempotency key after a failed save", async () => {
  await click("Edit order details");
  await change("Order id 1", "Corrected");
  await click("Save changes");
  const first = mocks.mutate.mock.calls[0][0];
  mocks.error = new Error("This analysis changed. Reload it before saving.");
  await act(async () => root.render(<UnderstandingEdits data={data()} documentId="doc" />));
  expect(container.querySelector<HTMLInputElement>('[aria-label="Order id 1"]')!.value).toBe("Corrected");
  expect(container.querySelector('[role="alert"]')?.textContent).toContain("Reload");
  await click("Save changes");
  expect(mocks.mutate.mock.calls[1][0].idempotency_key).toBe(first.idempotency_key);
});
