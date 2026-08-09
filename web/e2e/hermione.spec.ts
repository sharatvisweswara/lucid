import { expect, test, type Page } from "playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const backendOrigin = requiredEnv("E2E_BACKEND_ORIGIN");
const fixtureUrl = requiredEnv("E2E_FIXTURE_URL");
const uploadFile = requiredEnv("E2E_UPLOAD_FILE");
const screenshotDir = requiredEnv("E2E_SCREENSHOT_DIR");

const noteTitle = "Apollo Project Standup Notes";
const noteBody = [
  noteTitle,
  "",
  "Hermione keeps Apollo Project evidence in one place so Ada Lovelace can review the same facts across every source.",
  "The standup confirms the field research and checklist are aligned for the integration test.",
].join("\n");
const urlTitle = "Apollo Project Field Research";
const fileTitle = "Apollo Project Checklist";
const seededInboxTitle = "Apollo Project Inbox Status";
const secondSeededInboxTitle = "Apollo Project Inbox Decisions";
const quarantineSubject = "Apollo Project launch giveaway";
const recoverableFailureTitle = "Apollo Project Recoverable Failure";
const terminalFailureTitle = "Apollo Project Terminal Retry Failure";
const manualTitles = [noteTitle, urlTitle, fileTitle];
const seededInboxTitles = [seededInboxTitle, secondSeededInboxTitle];

function requiredEnv(name: string): string {
  const value = process.env[name];
  if (!value) {
    throw new Error(`Missing required env var ${name}`);
  }
  return value;
}

async function saveShot(page: Page, name: string) {
  await mkdir(screenshotDir, { recursive: true });
  await page.screenshot({
    path: path.join(screenshotDir, name),
    fullPage: true,
  });
}

async function waitForManualDocumentsReady() {
  const deadline = Date.now() + 90_000;
  let lastSeen: Array<{ title: string; status: string }> = [];
  while (Date.now() < deadline) {
    const response = await fetch(`${backendOrigin}/api/library?origin=manual`);
    if (response.ok) {
      const body = (await response.json()) as {
        items: Array<{ title: string; status: string }>;
      };
      const wanted = body.items.filter((item) => manualTitles.includes(item.title));
      lastSeen = wanted;
      if (wanted.length === 3 && wanted.every((item) => item.status === "ready")) {
        return;
      }
    }
    await pageWait(1000);
  }

  throw new Error(
    `Timed out waiting for manual note, URL, and file documents to reach ready. Saw: ${JSON.stringify(lastSeen)}`,
  );
}

function pageWait(ms: number) {
  return new Promise((resolve) => globalThis.setTimeout(resolve, ms));
}

async function inboxTitles(segment: "all" | "archived") {
  const response = await fetch(`${backendOrigin}/api/inbox?segment=${segment}`);
  expect(response.ok).toBeTruthy();
  const body = (await response.json()) as {
    items: Array<{ document: { title: string | null } }>;
  };
  return body.items.map((item) => item.document.title);
}

async function documentByTitle(title: string) {
  const response = await fetch(`${backendOrigin}/api/library?status=failed`);
  expect(response.ok).toBeTruthy();
  const body = (await response.json()) as {
    items: Array<{ id: string; title: string; status: string; error_message: string | null }>;
  };
  const document = body.items.find((item) => item.title === title);
  if (!document) {
    throw new Error(`Failed document ${JSON.stringify(title)} was not returned by the API.`);
  }
  return document;
}

async function documentDetail(id: string) {
  const response = await fetch(`${backendOrigin}/api/documents/${id}`);
  expect(response.ok).toBeTruthy();
  return (await response.json()) as {
    id: string;
    title: string;
    status: string;
    error_message: string | null;
  };
}

test.beforeEach(async ({ context }) => {
  await context.addInitScript(() => {
    if (window.sessionStorage.getItem("__hermione_e2e_reset__") === "1") {
      return;
    }
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.sessionStorage.setItem("__hermione_e2e_reset__", "1");
  });
});

test("walks Hermione through deterministic e2e ingestion and review", async ({
  page,
  baseURL,
}) => {
  if (!baseURL) throw new Error("Playwright baseURL is required.");

  await page.goto(baseURL);
  await expect(page.getByRole("heading", { name: "Point Hermione at a backend." })).toBeVisible();
  await page.locator('input[type="url"]').first().fill(backendOrigin);
  await saveShot(page, "01-onboarding.png");

  await page.getByRole("button", { name: "Connect Backend" }).click();
  await expect(page.getByRole("button", { name: "New Entry" })).toBeVisible();
  await expect(page.getByText(seededInboxTitle)).toBeVisible();
  await expect(page.getByText(secondSeededInboxTitle)).toBeVisible();
  await saveShot(page, "02-inbox.png");

  const seededInboxRow = page.getByRole("option", { name: seededInboxTitle });
  const secondSeededInboxRow = page.getByRole("option", { name: secondSeededInboxTitle });
  await seededInboxRow.click();
  const inboxDetailPane = page.locator("aside");
  await expect(inboxDetailPane.locator("article > header h2")).toHaveText(seededInboxTitle);

  await page.keyboard.press("x");
  await secondSeededInboxRow.click({ modifiers: ["Shift"] });
  const bulkActionBar = page.getByRole("status").filter({ hasText: "2 items marked" });
  await expect(bulkActionBar).toBeVisible();
  await expect(bulkActionBar.getByRole("button", { name: /^Archive/ })).toBeVisible();
  await saveShot(page, "02-inbox-multi-select.png");

  await bulkActionBar.getByRole("button", { name: /^Archive/ }).click();
  await expect(seededInboxRow).not.toBeVisible();
  await expect(secondSeededInboxRow).not.toBeVisible();
  await expect.poll(() => inboxTitles("all")).not.toEqual(expect.arrayContaining(seededInboxTitles));
  await expect.poll(() => inboxTitles("archived")).toEqual(expect.arrayContaining(seededInboxTitles));

  const undoToast = page.getByRole("status").filter({ hasText: "Archived 2 items" });
  await expect(undoToast).toBeVisible();
  await undoToast.getByRole("button", { name: /^Undo/ }).click();
  await expect(seededInboxRow).toBeVisible();
  await expect(secondSeededInboxRow).toBeVisible();
  await expect.poll(() => inboxTitles("all")).toEqual(expect.arrayContaining(seededInboxTitles));
  await expect.poll(() => inboxTitles("archived")).not.toEqual(expect.arrayContaining(seededInboxTitles));

  await seededInboxRow.click();
  await page.keyboard.press("x");
  await secondSeededInboxRow.click({ modifiers: ["Shift"] });
  await page
    .getByRole("status")
    .filter({ hasText: "2 items marked" })
    .getByRole("button", { name: /^Archive/ })
    .click();
  await expect.poll(() => inboxTitles("archived")).toEqual(expect.arrayContaining(seededInboxTitles));

  await page.getByRole("button", { name: "Archive", exact: true }).click();
  await expect(seededInboxRow).toBeVisible();
  await expect(secondSeededInboxRow).toBeVisible();

  await page.getByRole("button", { name: "New Entry" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
  await page.getByPlaceholder("Type your thoughts here…").fill(noteBody);
  await page.getByRole("button", { name: "Save note" }).click();
  await expect(page.getByText("Note saved.")).toBeVisible();

  await page.getByPlaceholder("Paste a URL to capture…").fill(fixtureUrl);
  await page.getByRole("button", { name: "Capture" }).click();
  await expect(page.getByText("Queued for processing.")).toBeVisible();
  await expect(page.getByText("Queued for processing.")).not.toBeVisible();

  await page.locator('input[type="file"]').setInputFiles(uploadFile);
  await expect(page.getByText("Queued for processing.")).toBeVisible();
  await saveShot(page, "03-command-center.png");
  await page.getByRole("button", { name: "Close" }).click();

  await waitForManualDocumentsReady();

  await page.goto(`${baseURL}/library`);
  await page.getByRole("tab", { name: "Manual" }).click();
  await expect(page.getByText(noteTitle)).toBeVisible();
  await expect(page.getByText(urlTitle)).toBeVisible();
  await expect(page.getByText(fileTitle, { exact: true })).toBeVisible();
  await saveShot(page, "04-library.png");

  await page.locator("main").getByRole("option", { name: urlTitle }).click();
  const detailPane = page.locator("aside");
  await expect(detailPane.locator("article > header h2")).toHaveText(urlTitle);
  await expect(detailPane.getByText("Automated Intelligence")).toBeVisible();
  await expect(detailPane.getByText("Full Article")).toBeVisible();
  await expect(detailPane.getByText("Entities detected")).toBeVisible();
  await expect(detailPane.getByRole("link", { name: "Open source" })).toBeVisible();
  await saveShot(page, "05-document-detail.png");

  await page.goto(`${baseURL}/graph`);
  await page.getByPlaceholder("Search entities…").fill("Ada Lovelace");
  await expect(page.getByRole("link", { name: /Ada Lovelace/ })).toBeVisible();
  await saveShot(page, "06-entities.png");

  await page.getByRole("link", { name: /Ada Lovelace/ }).click();
  await expect(page.getByText("Mentions")).toBeVisible();
  await expect(page.getByText(noteTitle)).toBeVisible();
  await saveShot(page, "07-entity-detail.png");

  await page.goto(`${baseURL}/intelligence`);
  await page.getByRole("tab", { name: "Search" }).click();
  await page.getByPlaceholder("Search the corpus…").fill("Apollo Project");
  await page.getByRole("button", { name: "Go" }).click();
  await expect(page.getByText(/results? found/i)).toBeVisible({ timeout: 60_000 });
  await expect(
    page.locator("main").getByRole("button", { name: new RegExp(urlTitle) }).first(),
  ).toBeVisible();
  await saveShot(page, "08-intelligence.png");

  await page.goto(`${baseURL}/quarantine`);
  await expect(page.getByText(quarantineSubject)).toBeVisible();
  await page.getByText(quarantineSubject).click();
  await expect(page.getByText("Message preview")).toBeVisible();
  await saveShot(page, "09-quarantine.png");

  await page.goto(`${baseURL}/settings`);
  await expect(page.getByRole("heading", { name: "Backend endpoint" })).toBeVisible();
  await expect(page.locator(`input[value="${backendOrigin}"]`)).toBeVisible();
  await page.getByRole("button", { name: "Test" }).click();
  await expect(page.getByText(/Hermione 0\.1\.0/)).toBeVisible();
  await page.getByRole("button", { name: "Processing" }).click();
  await expect(page.getByText(recoverableFailureTitle)).toBeVisible();
  await saveShot(page, "10-settings.png");
});

test("recovers a failed document and surfaces a terminal retry failure", async ({ page, baseURL }) => {
  if (!baseURL) throw new Error("Playwright baseURL is required.");

  await page.goto(baseURL);
  await page.locator('input[type="url"]').first().fill(backendOrigin);
  await page.getByRole("button", { name: "Connect Backend" }).click();
  await expect(page.getByRole("button", { name: "New Entry" })).toBeVisible();
  await page.goto(`${baseURL}/library?status=failed`);

  const recoverable = await documentByTitle(recoverableFailureTitle);
  expect(recoverable.status).toBe("failed");
  expect(recoverable.error_message).toContain("seeded recovery failure");

  const recoverableRow = page.getByRole("option", { name: recoverableFailureTitle });
  await expect(recoverableRow).toBeVisible();
  await expect(recoverableRow).toContainText("seeded recovery failure");
  await recoverableRow.click();
  const detailPane = page.locator("aside");
  await expect(detailPane.locator("article > header h2")).toHaveText(recoverableFailureTitle);
  await expect(detailPane.getByText("seeded recovery failure")).toBeVisible();
  await expect(detailPane.getByRole("button", { name: "Retry" })).toBeVisible();
  await saveShot(page, "11-failed-document-visible.png");

  const queuedRecovery = page.waitForResponse(
    (response) => response.url().endsWith(`/api/documents/${recoverable.id}/reprocess`) && response.request().method() === "POST",
  );
  await detailPane.getByRole("button", { name: "Retry" }).click();
  const recoveryResponse = await queuedRecovery;
  expect(recoveryResponse.status()).toBe(202);
  expect((await recoveryResponse.json()).status).toBe("pending");
  await expect.poll(async () => (await documentDetail(recoverable.id)).status, { timeout: 90_000 }).toBe("ready");

  await page.goto(`${baseURL}/library?selected=${recoverable.id}`);
  await expect(detailPane.locator("article > header h2")).toHaveText(recoverableFailureTitle);
  await expect(detailPane.getByText("Full Article")).toBeVisible();
  await expect(detailPane.getByText("seeded recovery failure")).not.toBeVisible();
  await expect(detailPane.getByRole("button", { name: "Retry" })).not.toBeVisible();
  await saveShot(page, "12-reprocess-ready.png");

  const terminal = await documentByTitle(terminalFailureTitle);
  expect(terminal.status).toBe("failed");
  await page.goto(`${baseURL}/library?status=failed`);
  const terminalRow = page.getByRole("option", { name: terminalFailureTitle });
  await terminalRow.click();
  await expect(detailPane.locator("article > header h2")).toHaveText(terminalFailureTitle);
  await expect(detailPane.getByRole("button", { name: "Retry" })).toBeVisible();

  const queuedTerminalRetry = page.waitForResponse(
    (response) => response.url().endsWith(`/api/documents/${terminal.id}/reprocess`) && response.request().method() === "POST",
  );
  await detailPane.getByRole("button", { name: "Retry" }).click();
  const terminalResponse = await queuedTerminalRetry;
  expect(terminalResponse.status()).toBe(202);
  expect((await terminalResponse.json()).status).toBe("pending");
  await expect.poll(async () => (await documentDetail(terminal.id)).status, { timeout: 90_000 }).toBe("failed");
  const terminalDetail = await documentDetail(terminal.id);
  expect(terminalDetail.error_message).toContain("normalization produced empty content");

  await page.goto(`${baseURL}/library?status=failed&selected=${terminal.id}`);
  await expect(detailPane.locator("article > header h2")).toHaveText(terminalFailureTitle);
  await expect(detailPane.getByText("normalization produced empty content")).toBeVisible();
  await expect(detailPane.getByRole("button", { name: "Retry" })).toBeVisible();
  await saveShot(page, "13-reprocess-terminal-failure.png");
});
