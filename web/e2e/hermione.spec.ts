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
const quarantineSubject = "Apollo Project launch giveaway";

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
  while (Date.now() < deadline) {
    const response = await fetch(`${backendOrigin}/api/library?origin=manual`);
    if (response.ok) {
      const body = (await response.json()) as {
        items: Array<{ title: string; status: string }>;
      };
      const wanted = body.items.filter((item) =>
        [noteTitle, urlTitle, fileTitle].includes(item.title),
      );
      if (wanted.length === 3 && wanted.every((item) => item.status === "ready")) {
        return;
      }
    }
    await pageWait(1000);
  }

  throw new Error("Timed out waiting for manual note, URL, and file documents to reach ready.");
}

function pageWait(ms: number) {
  return new Promise((resolve) => globalThis.setTimeout(resolve, ms));
}

test.beforeEach(async ({ context }) => {
  await context.addInitScript(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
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
  await saveShot(page, "02-inbox.png");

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
  await expect(page.getByText(fileTitle)).toBeVisible();
  await saveShot(page, "04-library.png");

  await page.locator("main").getByRole("button", { name: new RegExp(urlTitle) }).first().click();
  await expect(page.locator("aside").getByRole("heading", { name: urlTitle })).toBeVisible();
  await expect(page.locator("aside").getByText("Automated Intelligence")).toBeVisible();
  await expect(page.locator("aside").getByText("Full Article")).toBeVisible();
  await expect(page.locator("aside").getByText("Entities detected")).toBeVisible();
  await expect(page.locator("aside").getByRole("link", { name: "Open source" })).toBeVisible();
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
  await expect(page.getByText(/result/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(urlTitle)).toBeVisible();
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
  await expect(page.getByText("No items processing or failed")).toBeVisible();
  await saveShot(page, "10-settings.png");
});
