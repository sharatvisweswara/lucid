import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test } from "playwright/test";

for (const appearance of ["light", "dark"] as const) test(`connects a bank, selects account tiles and disconnects locally in ${appearance} mode`, async ({ context, page, request, baseURL }) => {
  if (!baseURL) throw new Error("Playwright baseURL is required.");
  const backend = process.env.E2E_BACKEND_ORIGIN;
  if (!backend) throw new Error("E2E_BACKEND_ORIGIN is required for the real browser bridge assets.");
  const origin = new URL(baseURL).origin;
  const account = { id: "checking", name: "Plaid Checking", type: "depository", subtype: "checking", last_four: "0000", currency: "USD" };
  const credit = { id: "card", name: "Plaid Credit Card", type: "credit", subtype: "credit card", last_four: "3333", currency: "USD" };
  const stream = {
    id: "fixture-bank", kind: "plaid", title: "Fixture bank", mode: "capture", enabled: true,
    selected_accounts: [{ name: account.name, last_four: account.last_four }],
    config: { account_ids: [account.id], environment: "sandbox" }, created_at: "2026-01-01T00:00:00Z",
    sync_status: "completed", last_success_at: "2026-01-01T00:00:00Z",
    sync_coverage: { history_start: null, scan_in_progress: true, accounts: [
      { ...account, update_status: "NOT_READY", ledger_balance: "123.00" },
    ] },
  };
  const archived = { ...stream, id: "archived-bank", kind: "teller", title: "Historic bank", enabled: false, sync_status: "disabled" };
  const existing = {
    ...stream, id: "existing-bank", title: "Harbor Community Bank", sync_coverage: null, last_success_at: null,
    config: { account_ids: ["selected-2", "selected-1"], environment: "sandbox" },
    selected_accounts: [
      { name: "Spending Account", last_four: "0042" },
      { name: "Long-term Savings", last_four: null },
    ],
    sync_status: "idle",
  };
  let authorized = false;
  let exchangeCount = 0;
  let connected = false;
  let selected: unknown = null;
  let deletions = 0;
  const jsErrors: string[] = [];
  page.on("pageerror", (error) => jsErrors.push(error.message));
  const capabilities = { triage: true, handled_state: true, dev_streams: false, graph_viz: false };
  const root = "/api/streams/plaid";
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    // Replace only the provider widget. Exercise the shipped bridge script and
    // its same-tab OAuth return using the same browser session.
    if (url.href === "https://cdn.plaid.com/link/v2/stable/link-initialize.js") {
      return route.fulfill({ contentType: "application/javascript", body: `
        window.Plaid = { create(options) { return { open() {
          if (options.token !== "test-link-only") throw Error("Unexpected test Link token");
          if (!options.receivedRedirectUri) location.assign(location.pathname + "?oauth_state_id=fixture");
          else if (new URL(options.receivedRedirectUri).searchParams.get("oauth_state_id") === "fixture")
            options.onSuccess("public-test-only");
        } }; } };
      ` });
    }
    if (url.origin !== origin) {
      // The app imports web fonts. Keep this test fully offline with fallback fonts.
      if (route.request().resourceType() === "stylesheet") return route.fulfill({ contentType: "text/css", body: "" });
      return route.abort();
    }
    const path = url.pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/bootstrap") return route.fulfill({ json: {
      product_name: "Lucid", backend_version: "0.1.1", api_version: "2026-06-16", capabilities, supported_stream_kinds: ["plaid"],
    } });
    if (path === "/api/capabilities") return route.fulfill({ json: capabilities });
    if (path === "/api/streams") return route.fulfill({ json: connected ? [archived, existing, stream] : [archived, existing] });
    if (["/api/intelligence/recent", "/api/processing-queue"].includes(path)) return route.fulfill({ json: [] });
    if (path === root + "/config") return route.fulfill({ json: { configured: true, environment: "sandbox" } });
    if (path === root + "/connect") return route.fulfill({ json: { id: "fixture", url: root + "/browser/enroll#fixture", expires_in_seconds: 300 } });
    if ([root + "/browser/enroll", root + "/browser/app.js"].includes(path)) {
      // Static HTML and JS from this build; no real setup or provider calls.
      const asset = await request.get(new URL(path, backend).href);
      expect(asset.ok()).toBe(true);
      return route.fulfill({ response: asset });
    }
    if (path === root + "/browser/config") {
      expect(route.request().postDataJSON()).toEqual({ capability: "fixture" });
      return route.fulfill({ json: { link_token: "test-link-only" } });
    }
    if (path === root + "/browser/complete") {
      expect(route.request().postDataJSON()).toEqual({ capability: "fixture", public_token: "public-test-only" });
      exchangeCount++;
      authorized = true;
      return route.fulfill({ json: { status: "select_accounts" } });
    }
    if (path === root + "/connect/fixture") return route.fulfill({ json: {
      id: "fixture", status: authorized ? "select_accounts" : "pending", stream_id: null, accounts: authorized ? [account, credit] : [],
    } });
    if (path === root + "/connect/fixture/activate") {
      selected = route.request().postDataJSON();
      connected = true;
      return route.fulfill({ json: stream });
    }
    if (path === "/api/streams/fixture-bank" && route.request().method() === "DELETE") {
      connected = false;
      deletions++;
      return route.fulfill({ status: 204, body: "" });
    }
    if (path === "/api/activity") return route.fulfill({ json: {
      items: [], next_cursor: null, active: [], observed_at: stream.created_at, history_started_at: null, worker_status: "online",
    } });
    if (path === "/api/inbox") return route.fulfill({ json: { items: [], cursor: null } });
    return route.fulfill({ status: 404, json: { error: { code: "fixture_missing", message: "Unexpected test route" } } });
  });
  await context.addInitScript((value) => localStorage.setItem("lucid-backend-origin", value), origin);
  await page.emulateMedia({ colorScheme: appearance });
  await page.goto("/settings?tab=sources");
  const archivedCard = page.getByRole("listitem").filter({ hasText: "Historic bank" });
  await expect(archivedCard.getByText("Archived bank source")).toBeVisible();
  await expect(archivedCard.getByRole("button")).toHaveCount(0);
  const subscriptions = page.getByRole("list", { name: "Subscriptions", exact: true });
  const bank = subscriptions.locator(":scope > li").filter({ has: page.getByRole("heading", { name: "Harbor Community Bank" }) });
  const names = bank.getByRole("list", { name: "Selected accounts" }).getByRole("listitem");
  await expect(names).toHaveCount(2);
  await expect(names.nth(0)).toContainText("Spending Account");
  await expect(names.nth(0)).toContainText("0042");
  await expect(names.nth(1)).toHaveText("Long-term Savings");
  await expect(bank).not.toContainText("selected-");
  await expect(bank).not.toContainText("Balance");
  if (process.env.E2E_SCREENSHOT_DIR) {
    await mkdir(process.env.E2E_SCREENSHOT_DIR, { recursive: true });
    const initialSize = page.viewportSize();
    await page.setViewportSize({ width: 390, height: 844 });
    await bank.screenshot({ animations: "disabled", path: path.join(process.env.E2E_SCREENSHOT_DIR, `plaid-subscription-${appearance}.png`) });
    expect(await bank.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    if (initialSize) await page.setViewportSize(initialSize);
  }
  await page.getByRole("button", { name: "New Entry" }).click();
  await page.getByRole("button", { name: "Plaid Read bank transactions and balances" }).click();
  await expect(page.getByText("Sandbox · Simulated bank data")).toBeVisible();
  await page.getByRole("button", { name: "Connect a bank" }).click();
  const popupEvent = context.waitForEvent("page");
  await page.getByRole("link", { name: "Continue in browser" }).click();
  const popup = await popupEvent;
  await expect(popup.getByText("Bank connected. Return to Lucid to choose accounts and start sync.")).toBeVisible();
  expect(exchangeCount).toBe(1);
  expect(popup.url()).toBe(origin + root + "/browser/enroll");
  expect(await popup.evaluate(() => sessionStorage.getItem("lucid.plaid.setup"))).toBeNull();
  expect(await popup.evaluate(() => !!window.opener)).toBe(false);
  await popup.close();
  await page.bringToFront();
  const sync = page.getByRole("button", { name: "Start sync" });
  await expect(sync).toBeDisabled();
  const desktop = page.viewportSize();
  const checking = page.getByRole("checkbox", { name: /Plaid Checking.*0000/ });
  const cardAccount = page.getByRole("checkbox", { name: /Plaid Credit Card.*3333/ });
  await page.setViewportSize({ width: 459, height: 395 });
  await expect(page.locator("html")).toHaveAttribute("data-theme", appearance === "dark" ? "amber-midnight" : "paper-foundation");
  await page.getByText("Plaid Checking", { exact: true }).click();
  await expect(checking).toBeChecked();
  await expect(cardAccount).not.toBeChecked();
  await checking.focus();
  await page.keyboard.press("Tab");
  await expect(cardAccount).toBeFocused();
  await page.keyboard.press("Space");
  await expect(cardAccount).toBeChecked();
  await page.keyboard.press("Space");
  await expect(cardAccount).not.toBeChecked();
  await expect(sync).toBeEnabled();
  await expect(page.getByRole("button", { name: "Cancel connection" })).toBeInViewport({ ratio: 1 });
  // Inspect the usual pointer state after checking keyboard focus and toggling.
  await page.getByText("Choose accounts to sync", { exact: true }).click();
  if (process.env.E2E_SCREENSHOT_DIR) {
    await mkdir(process.env.E2E_SCREENSHOT_DIR, { recursive: true });
    await page.screenshot({ animations: "disabled", path: path.join(process.env.E2E_SCREENSHOT_DIR, `plaid-account-selection-${appearance}.png`) });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(sync).toBeInViewport();
  if (process.env.E2E_SCREENSHOT_DIR) {
    await page.screenshot({ animations: "disabled", path: path.join(process.env.E2E_SCREENSHOT_DIR, `plaid-account-selection-narrow-${appearance}.png`) });
  }
  await page.setViewportSize({ width: 300, height: 660 });
  const tileGrid = page.locator(".plaid-picker-grid");
  expect(await tileGrid.evaluate((grid) => getComputedStyle(grid).gridTemplateColumns.split(" ").length)).toBe(1);
  await expect(sync).toBeInViewport();
  await sync.click();
  if (desktop) await page.setViewportSize(desktop);
  await expect.poll(() => selected).toEqual({ account_ids: ["checking"] });
  await expect(page.getByText("Bank transaction history is updating")).toBeVisible();
  await expect(page.getByText(/Waiting for bank data/)).toContainText("Balance USD 123.00");
  await page.getByRole("button", { name: "Close" }).click();
  const card = subscriptions.locator(":scope > li").filter({ has: page.getByRole("heading", { name: "Fixture bank" }) });
  const syncedAccounts = card.getByRole("list", { name: "Selected accounts" });
  await expect(syncedAccounts.getByRole("listitem")).toHaveCount(1);
  await expect(syncedAccounts).toContainText(account.name);
  await expect(syncedAccounts).not.toContainText(credit.name);
  await card.getByRole("button", { name: "Disconnect bank" }).click();
  await card.getByRole("button", { name: "Cancel" }).click();
  expect(deletions).toBe(0);
  await card.getByRole("button", { name: "Disconnect bank" }).click();
  await card.getByRole("button", { name: "Disconnect from Lucid" }).click();
  await expect(card).toHaveCount(0);
  expect(deletions).toBe(1);
  await expect(page.getByText("Something went wrong!", { exact: true })).toHaveCount(0);
  expect(jsErrors).toEqual([]);
});
