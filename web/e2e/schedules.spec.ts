import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test } from "playwright/test";
import type { ChatMessage } from "../src/data/types";
import type { Schedule, ScheduleDefinition, ScheduleRun } from "../src/data/schedules";

const times = ["2026-11-01T08:30:00Z", "2026-11-08T09:30:00Z", "2026-11-15T09:30:00Z"];
const now = "2026-10-30T12:00:00Z";
const email = {
  id: "42000000-0000-4000-8000-000000000001",
  kind: "email",
  title: "Fixture mailbox",
  enabled: true,
  local_only: false,
  last_success_at: now,
  accounts: [],
};
const bank = {
  ...email,
  id: "42000000-0000-4000-8000-000000000002",
  kind: "plaid",
  title: "Fixture credit union",
  local_only: true,
  accounts: [
    { id: "local-ref-1", name: "Checking" },
    { id: "local-ref-2", name: "Savings" },
  ],
};
const profiles = [
  { id: "chat", label: "Local chat", model: "fixture-local", local: true, available: true },
  { id: "external", label: "Hosted chat", model: "fixture-hosted", local: false, available: true },
  { id: "absent", label: "Missing", model: "absent", local: true, available: false },
];

for (const appearance of ["light", "dark"] as const)
  test(`author, control and continue a scheduled run in ${appearance} mode`, async ({
    context,
    page,
    baseURL,
  }) => {
    if (!baseURL) throw new Error("An isolated web origin is required");
    const origin = new URL(baseURL).origin;
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.emulateMedia({ colorScheme: appearance });
    if (appearance === "dark") await page.setViewportSize({ width: 390, height: 844 });
    let saved: Schedule | null = null;
    const runs = new Map<string, ScheduleRun>();
    let submitted: ScheduleDefinition | undefined;
    let acceptedRevision: string | undefined;
    const keys: string[] = [];
    const capabilities = { triage: true, handled_state: true, dev_streams: false, graph_viz: false };
    const messages: ChatMessage[] = [
      {
        id: "answer",
        role: "assistant",
        content: "The fixture email sets a Friday deadline.",
        tool_trace: [{ scheduled_read: true, ok: true, tool_name: "search_records", arguments: {}, returned_document_ids: ["fixture-doc"] }],
        status: "ready",
      },
    ];
    const conversation = () => ({
      id: "existing-thread",
      title: "Weekly review",
      status: "ready",
      created_at: now,
      updated_at: now,
      messages,
      active_turn: null,
    });
    let continued = false;
    function createRun(draft: ScheduleDefinition, trigger: "test" | "manual"): ScheduleRun {
      const id = "run-" + trigger;
      const value: ScheduleRun = {
        id,
        schedule_id: trigger === "test" ? null : "schedule-1",
        name: draft.name,
        trigger,
        status: trigger === "test" ? "queued" : "interrupted",
        scheduled_for: now,
        window_start: "2026-10-29T07:00:00Z",
        window_end: "2026-10-30T07:00:00Z",
        timezone: draft.timezone,
        model_label: "Local chat · fixture-local",
        model: "fixture-local",
        profile_id: draft.profile_id,
        conversation_id: "existing-thread",
        turn_id: "turn1",
        assistant_message_id: "answer",
        coverage: { eligible_count: 2, reviewed_count: 2 },
        error_code: trigger === "test" ? null : "outcome_unknown",
        attempt: 1,
        created_at: now,
      };
      runs.set(id, value);
      return value;
    }
    await context.route("**/*", async (route) => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.origin !== origin)
        return req.resourceType() === "stylesheet"
          ? route.fulfill({ contentType: "text/css", body: "" })
          : route.abort();
      const endpoint = url.pathname;
      if (!endpoint.startsWith("/api/")) return route.continue();
      const json = (value: unknown) => route.fulfill({ json: value });
      if (endpoint === "/api/bootstrap")
        return json({
          product_name: "Lucid",
          backend_version: "0.1.1",
          api_version: "2026-06-16",
          capabilities,
          supported_stream_kinds: ["email", "plaid"],
        });
      if (endpoint === "/api/capabilities") return json(capabilities);
      if (["/api/streams", "/api/intelligence/recent", "/api/processing-queue"].includes(endpoint))
        return json([]);
      if (endpoint === "/api/inbox") return json({ items: [], cursor: null });
      if (endpoint === "/api/activity") {
        const event = {
          id: "event",
          run_id: "run-manual",
          status: "succeeded",
          category: "scheduled_ai",
          stage: "result",
          title: "Scheduled AI",
          message: "Run completed.",
          counts: {},
          occurred_at: now,
        };
        return json({
          items: runs.has("run-manual") ? [event] : [],
          active: [],
          next_cursor: null,
          worker_status: "online",
          observed_at: now,
        });
      }
      if (endpoint === "/api/schedules/profiles") return json({ items: profiles });
      if (endpoint === "/api/schedules/sources") return json({ items: [bank, email] });
      if (endpoint === "/api/schedules/preview") {
        if (req.postDataJSON().cron === "bad")
          return route.fulfill({
            status: 422,
            json: { error: { code: "invalid_cron", message: "Enter five cron fields." } },
          });
        return json({ occurrences: times });
      }
      if (endpoint === "/api/schedules" && req.method() === "GET")
        return json({ items: saved ? [saved] : [] });
      if (
        endpoint === "/api/schedules" ||
        (endpoint === "/api/schedules/schedule-1" && req.method() === "PUT")
      ) {
        if (req.method() === "PUT") acceptedRevision = req.headers()["if-match"];
        const definition = req.postDataJSON() as ScheduleDefinition;
        saved = {
          ...definition,
          id: "schedule-1",
          revision: (saved?.revision ?? 0) + 1,
          enabled: true,
          archived: false,
          next_due_at: times[0],
        };
        return json(saved);
      }
      if (endpoint.endsWith("/pause") || endpoint.endsWith("/resume")) {
        saved = {
          ...saved!,
          enabled: endpoint.endsWith("/resume"),
          next_due_at: endpoint.endsWith("/resume") ? times[0] : null,
        };
        return json(saved);
      }
      if (endpoint === "/api/schedules/test") {
        submitted = req.postDataJSON();
        keys.push(req.headers()["idempotency-key"]);
        return json(createRun(submitted!, "test"));
      }
      if (endpoint === "/api/schedules/schedule-1/run") {
        keys.push(req.headers()["idempotency-key"]);
        return json(createRun(saved!, "manual"));
      }
      if (endpoint === "/api/schedules/runs")
        return json({
          items: [...runs.values()].filter(
            (r) =>
              !url.searchParams.get("schedule_id") || r.schedule_id === url.searchParams.get("schedule_id"),
          ),
          next_cursor: null,
        });
      if (endpoint === "/api/schedules/runs/run-manual/retry") {
        keys.push(req.headers()["idempotency-key"]);
        const r = runs.get("run-manual")!;
        r.status = "succeeded";
        r.error_code = null;
        r.attempt = 2;
        return json(r);
      }
      if (endpoint.startsWith("/api/schedules/runs/")) return json(runs.get(endpoint.split("/").at(-1)!));
      if (endpoint === "/api/intelligence/chat/conversations/existing-thread") return json(conversation());
      if (endpoint === "/api/intelligence/chat/turns") {
        expect(req.postDataJSON().conversation_id).toBe("existing-thread");
        messages.push(
          { id: "next-user", role: "user", content: req.postDataJSON().message, status: "ready" },
          {
            id: "next-answer",
            role: "assistant",
            content: "The request is in the fixture message.",
            status: "ready",
          },
        );
        continued = true;
        return json({
          turn: { id: "next-turn", event_sequence: 1 },
          conversation: conversation(),
          user_message: messages[1],
          assistant_message: messages[2],
        });
      }
      if (endpoint === "/api/intelligence/chat/turns/next-turn/events") {
        const payload = {
          turn: { id: "next-turn", status: "succeeded", event_sequence: 2 },
          conversation: conversation(),
          user_message: messages[1],
          assistant_message: messages[2],
        };
        return route.fulfill({
          contentType: "text/event-stream",
          body: "id: 2\nevent: message_completed\ndata: " + JSON.stringify(payload) + "\n\n",
        });
      }
      return route.fulfill({
        status: 404,
        json: { error: { code: "fixture_missing", message: "Unexpected fixture route" } },
      });
    });
    await context.addInitScript((v) => localStorage.setItem("lucid-backend-origin", v), origin);
    await page.goto("/settings?tab=schedules");
    await expect(page.getByRole("heading", { name: "Schedules", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "New schedule", exact: true }).click();
    await page.getByRole("button", { name: "Compare receipts and postings" }).click();
    await expect(page.getByLabel("Date used")).toHaveValue("source");
    await page.getByRole("checkbox", { name: "Fixture mailbox" }).check();
    await page.getByRole("checkbox", { name: "Fixture credit union" }).check();
    await expect(page.getByRole("button", { name: "Test run" })).toBeDisabled();
    await page.getByRole("checkbox", { name: "Checking", exact: true }).check();
    await expect(page.getByRole("button", { name: "Test run" })).toBeEnabled();
    await expect(page.getByRole("option", { name: /Hosted chat/ })).toHaveJSProperty("disabled", true);
    await page.getByRole("button", { name: "Transactions to review", exact: true }).click();
    await expect(page.getByRole("option", { name: /Hosted chat/ })).toHaveJSProperty("disabled", true);
    await expect(page.getByRole("button", { name: "Save schedule" })).toBeDisabled();
    const account = page.getByLabel("Checking", { exact: true });
    await account.focus();
    await account.press("Space");
    await expect(account).toBeChecked();
    if (process.env.E2E_SCREENSHOT_DIR) {
      await mkdir(process.env.E2E_SCREENSHOT_DIR, { recursive: true });
      await page.getByRole("group", { name: "Evidence", exact: true }).screenshot({
        path: path.join(process.env.E2E_SCREENSHOT_DIR, `schedule-evidence-${appearance}.png`),
      });
    }
    await expect(page.getByRole("button", { name: "Save schedule" })).toBeEnabled();
    await page.getByRole("button", { name: "Morning email brief", exact: true }).click();
    await page.getByLabel("Model profile").selectOption("external");
    await expect(page.getByRole("button", { name: "Save schedule" })).toBeDisabled();
    await page.getByLabel(/Allow this hosted model/).check();
    await expect(page.getByRole("button", { name: "Test run" })).toBeEnabled();
    await page.getByLabel("Model profile").selectOption("chat");
    await page.getByRole("combobox", { name: "Repeat", exact: true }).selectOption("custom");
    await page.getByLabel("Cron expression").fill("bad");
    await expect(page.getByText("Enter five cron fields.")).toBeVisible();
    await page.getByLabel("Cron expression").fill("30 1 * * 0");
    await page.getByLabel("Time zone", { exact: true }).fill("America/Los_Angeles");
    await expect(page.getByText("GMT-7", { exact: false }).first()).toBeVisible();
    await page.getByRole("button", { name: "Test run" }).click();
    await expect(page.getByText("Waiting for the scheduled AI worker.")).toBeVisible();
    runs.get("run-test")!.status = "running";
    await expect(page.getByText("The worker is preparing evidence or generating the answer.")).toBeVisible();
    runs.get("run-test")!.status = "succeeded";
    await expect(page.getByRole("region", { name: "Run details" })).toContainText("Completed");
    expect(submitted?.scope).toEqual({ stream_ids: [email.id], account_ids: [], time_basis: "received" });
    expect(submitted?.allow_hosted).toBe(false);
    await page.getByRole("button", { name: "Save schedule" }).click();
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("Name", { exact: true }).fill("My weekly review");
    await page.getByRole("button", { name: "Save schedule" }).click();
    await expect(page.getByRole("heading", { name: "My weekly review" })).toBeVisible();
    expect(acceptedRevision).toBe("1");
    await page.getByRole("button", { name: "Pause", exact: true }).click();
    await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();
    await page.getByRole("button", { name: "Resume" }).click();
    await expect(page.getByRole("button", { name: "Pause", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Run now", exact: true }).click();
    await expect(page.getByText(/model may have processed/)).toBeVisible();
    await page.getByRole("button", { name: "Retry run", exact: true }).click();
    await expect(page.getByRole("region", { name: "Run details" })).toContainText("Completed");
    expect(keys).toHaveLength(3);
    expect(new Set(keys).size).toBe(3);
    expect(keys.every(Boolean)).toBe(true);
    if (process.env.E2E_SCREENSHOT_DIR) {
      await mkdir(process.env.E2E_SCREENSHOT_DIR, { recursive: true });
      await page
        .getByRole("region", { name: "Run details" })
        .screenshot({ path: path.join(process.env.E2E_SCREENSHOT_DIR, `schedule-run-${appearance}.png`) });
    }
    await page.getByRole("link", { name: "Open chat" }).click();
    await expect(page).toHaveURL(/mode=chat.*session=existing-thread/);
    await expect(page.getByText("The fixture email sets a Friday deadline.")).toBeVisible();
    await page.getByText("Read operations", {exact:true}).click();
    await expect(page.getByText("search records · 1 record returned")).toBeVisible();
    await page.getByPlaceholder("Message your corpus…").fill("Which message?");
    await page.getByPlaceholder("Message your corpus…").press("Enter");
    await expect(page.getByText("The request is in the fixture message.")).toBeVisible();
    expect(continued).toBe(true);
    await page.reload();
    await expect(page.getByText("The request is in the fixture message.")).toBeVisible();
    await page.goto("/activity");
    await page.getByLabel("Activity type").selectOption("scheduled_ai");
    await page.getByRole("link", { name: "View scheduled run" }).click();
    await expect(page.getByRole("region", { name: "Run details" })).toBeVisible();
    expect(await page.locator("vite-error-overlay").count()).toBe(0);
    expect(errors).toEqual([]);
  });
