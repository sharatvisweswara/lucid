import { expect, test } from "playwright/test";
import type { Document, DocumentStatus } from "../src/data/types";

test("Library shows required understanding progress and retries a failed run", async ({ context, page, baseURL }) => {
  const origin = new URL(baseURL!).origin;
  await context.addInitScript(value => localStorage.setItem("lucid-backend-origin", value), origin);
  const id = "77777777-7777-4777-8777-777777777777";
  let status: DocumentStatus = "processing";
  let retries = 0;
  let reportStatus = "queued";
  const doc = (): Document => ({
    id, title: "Understanding fixture", status, processing_stage: status === "ready" ? null : "understanding",
    content_type: "text/plain", normalized_content: "A short fixture note.", summary: null, source_meta: {},
    url: null, stream_id: null, stream_kind: null, external_id: null, source_name: "note",
    error_message: status === "failed" ? "Understanding could not finish." : null,
    created_at: "2026-11-29T02:00:00Z", updated_at: "2026-11-29T02:00:00Z",
  });
  const capabilities = { triage: true, handled_state: true, graph_viz: false, dev_streams: false };
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    const path = url.pathname;
    if (!path.startsWith("/api/")) return route.continue();
    const json = (value: unknown) => route.fulfill({ json: value });
    if (path === "/api/bootstrap") return json({product_name:"Lucid",backend_version:"0.1.1",api_version:"2026-06-16",capabilities,supported_stream_kinds:["email"]});
    if (path === "/api/capabilities") return json(capabilities);
    if (path === "/api/library") return json({ items: [doc()], cursor: null });
    if (path === "/api/inbox") return json({ items: [], cursor: null });
    if (path === "/api/activity") return json({ items: [], active: [], next_cursor: null, worker_status: "online" });
    if (path === `/api/documents/${id}`) return json(doc());
    if (path === `/api/documents/${id}/reprocess` && route.request().method() === "POST") {
      retries++;
      status = "processing";
      reportStatus = "queued";
      return json(doc());
    }
    if (path === `/api/documents/${id}/understanding`) return json({
      enabled: true, run_id: "synthetic", attempt: retries + 1, status: reportStatus, evidence_generation: "fixture",
      report: reportStatus === "succeeded" ? { extraction: { "commerce.order": { status: "succeeded", empty: true, objects: [], source_objects: [] } } } : null,
    });
    return json([]);
  });
  await page.goto(`/library?selected=${id}`);
  const detail = page.locator("article").filter({ has: page.getByRole("heading", { name: "Understanding fixture" }) });
  await expect(detail.getByText("Waiting for document understanding to finish")).toBeVisible();
  await detail.getByText("Document understanding", { exact: true }).click();
  await expect(detail.getByText(/Analysis queued/)).toBeVisible();
  status = "failed";
  reportStatus = "failed";
  await expect(detail.getByText("Understanding could not finish.")).toBeVisible();
  await detail.getByRole("button", { name: "Retry", exact: true }).click();
  await expect.poll(() => retries).toBe(1);
  await expect(detail.getByText("Waiting for document understanding to finish")).toBeVisible();
  status = "ready";
  reportStatus = "succeeded";
  await expect(detail.getByText("Analysis complete")).toBeVisible();
  await expect(detail.getByText("No matching objects found in the captured content.")).toBeVisible();
  await expect(detail.getByText("Waiting for document understanding to finish")).toHaveCount(0);
});
