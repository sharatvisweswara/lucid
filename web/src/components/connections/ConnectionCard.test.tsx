// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { beforeEach, afterEach, expect, it, vi } from "vitest";
import type { DocumentConnection } from "@/data/types";
import { ConnectionCard } from "./ConnectionCard";

const mocks = vi.hoisted(() => ({ mutate: vi.fn(), error: null as Error | null }));
vi.mock("@/data/hooks", () => ({ useReviewConnection: () => ({ mutate: mocks.mutate, isPending: false, isError: !!mocks.error, error: mocks.error }), useDocumentUnderstanding: () => ({ data: { source: { title: "Original title", structured: {}, parts: [{ id: "body", text: "The complete original body." }] } } }) }));
(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root, container: HTMLDivElement;
function card(): DocumentConnection {
  return { id: "connection", builder_id: "registered-builder", label: "Same order", predicate: "same_order", version: 1, input_hash: "hash", review_version: 0,
    status: "suggested", applicable: true, comparison: { kind: "reference", reasons: ["same_supported_scope", "same_supported_reference"], contradictions: [], missing: [] }, created_at: "2026-11-24T00:00:00Z", confirmation: null, defer_until: null,
    participants: ["Confirmation", "Shipping update"].map((title, index) => ({ role: index ? "right" : "left", document_id: `doc${index}`, object_revision_id: `object${index}`, object_key: `key${index}`, source_title: title, details: { merchant: "Example shop", order_id: "A-1" }, event: { status: null, times: [], scope: "Example shop", reference: "A-1" }, observed_at: "2026-11-24T00:00:00Z", passages: [{ field: "order_id", text: `Source ${title} has reference A-1.`, anchor: { pointer: "/body" } }], saved_fields: [] })) };
}
const click = async (text: string) => { const button = Array.from(container.querySelectorAll("button")).find(button => button.textContent === text); expect(button).toBeTruthy(); await act(async () => button!.click()); };
beforeEach(async () => { mocks.mutate.mockReset(); mocks.error = null; container = document.createElement("div"); document.body.append(container); root = createRoot(container); await act(async () => root.render(<ConnectionCard connection={card()} />)); });
afterEach(async () => { await act(async () => root.unmount()); container.remove(); });

it("shows both sources and their matching evidence, with no automatic confirmation", async () => {
  expect(mocks.mutate).not.toHaveBeenCalled();
  expect(container.textContent).toContain("Confirmation");
  expect(container.textContent).toContain("Shipping update");
  expect(container.querySelectorAll("blockquote")).toHaveLength(2);
  expect(container.textContent).not.toMatch(/\d+%/);
  await click("Confirm connection");
  expect(mocks.mutate.mock.calls[0][0]).toMatchObject({ id: "connection", request: { action: "confirm", input_hash: "hash", review_version: 0 } });
});

it("keeps similarity suggestions explicit and refuses stale confirmation", async () => {
  const value = card(); value.comparison.kind = "similarity"; value.applicable = false; value.status = "needs_review";
  await act(async () => root.render(<ConnectionCard connection={value} />));
  expect(container.textContent).toContain("no shared reference");
  expect(Array.from(container.querySelectorAll("button")).find(button => button.textContent === "Confirm connection")!.disabled).toBe(true);
  expect(mocks.mutate).not.toHaveBeenCalled();
});

it("reuses the exact date and idempotency key after a failed defer request", async () => {
  await click("Later · 7 days"); const first = mocks.mutate.mock.calls[0][0].request;
  mocks.error = new Error("Please retry"); await act(async () => root.render(<ConnectionCard connection={card()} />));
  await click("Later · 7 days"); expect(mocks.mutate.mock.calls[1][0].request).toEqual(first);
  expect(container.querySelector('[role="alert"]')?.textContent).toContain("Please retry");
});

it("offers undo for confirmed and rejected decisions", async () => {
  const value = card(); value.status = "confirmed"; value.review_version = 1; value.confirmation = { decision_id: "decision", origin: "user" };
  await act(async () => root.render(<ConnectionCard connection={value} />)); await click("Undo connection");
  expect(mocks.mutate.mock.calls[0][0].request.action).toBe("revoke");
  value.status = "rejected"; await act(async () => root.render(<ConnectionCard connection={value} />)); await click("Undo decision");
  expect(mocks.mutate.mock.calls[1][0].request.action).toBe("restore");
});

it("opens the complete original inline without leaving the review", async () => {
  const summary = container.querySelector("summary")!;
  await act(async () => { summary.click(); await new Promise(resolve => setTimeout(resolve, 5)); });
  expect(container.textContent).toContain("The complete original body.");
  expect(mocks.mutate).not.toHaveBeenCalled();
});


it("labels rule confirmations distinctly and keeps undo a personal action", async () => {
  const value=card(); value.status="confirmed";value.review_version=1;
  value.confirmation={decision_id:"decision",origin:"rule",policy:{id:"exact",label:"Amazon order IDs",revision:1,fingerprint:"hash"}};
  await act(async () => root.render(<ConnectionCard connection={value} />));
  expect(container.textContent).toContain("Confirmed automatically");
  expect(container.textContent).toContain("Matched by your rule: Amazon order IDs.");
  expect(mocks.mutate).not.toHaveBeenCalled();
  await click("Undo connection");
  expect(mocks.mutate.mock.calls[0][0].request.action).toBe("revoke");
});
