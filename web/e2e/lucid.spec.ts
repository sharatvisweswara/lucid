import { expect, test, type Page } from "playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const backendOrigin = requiredEnv("E2E_BACKEND_ORIGIN");
const fixtureUrl = requiredEnv("E2E_FIXTURE_URL");
const rssFixtureUrl = requiredEnv("E2E_RSS_FIXTURE_URL");
const uploadFile = requiredEnv("E2E_UPLOAD_FILE");
const screenshotDir = requiredEnv("E2E_SCREENSHOT_DIR");

const noteTitle = "Apollo Project Standup Notes";
const noteBody = [
  noteTitle,
  "",
  "Lucid keeps Apollo Project evidence in one place so Ada Lovelace can review the same facts across every source.",
  "The standup confirms the field research and checklist are aligned for the integration test.",
].join("\n");
const urlTitle = "Apollo Project Field Research";
const fileTitle = "Apollo Project Checklist";
const seededInboxTitle = "Apollo Project Inbox Status";
const secondSeededInboxTitle = "Apollo Project Inbox Decisions";
const admittedQuarantineSubject = "Apollo Project retained launch brief";
const rejectedQuarantineSubject = "Apollo Project launch giveaway";
const admittedQuarantineDocumentTitle = "Apollo Project Briefing";
const recoverableFailureTitle = "Apollo Project Recoverable Failure";
const terminalFailureTitle = "Apollo Project Terminal Retry Failure";
const rssStreamTitle = "Apollo Project RSS Stream";
const rssItemTitle = "Apollo Project RSS Field Report";
const canonicalEntityName = "Lucid E2E Canonical Lab";
const duplicateEntityName = "Lucid E2E Legacy Lab";
const temporaryEntityAlias = "Lucid E2E Archive Lab";
const canonicalEntityDocumentTitle = "Entity Merge Canonical Evidence";
const duplicateEntityDocumentTitle = "Entity Merge Legacy Evidence";
const overlapEntityDocumentTitle = "Entity Merge Overlap Evidence";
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

async function quarantineItems() {
  const response = await fetch(`${backendOrigin}/api/quarantine`);
  expect(response.ok).toBeTruthy();
  return (await response.json()) as {
    items: Array<{
      ledger_id: number;
      subject: string | null;
      sender: string | null;
      labels: string[];
      scores: Record<string, number>;
      decided_by_rule: string;
    }>;
  };
}

async function libraryTitles(origin: "manual" | "stream") {
  const response = await fetch(`${backendOrigin}/api/library?origin=${origin}`);
  expect(response.ok).toBeTruthy();
  const body = (await response.json()) as { items: Array<{ title: string }> };
  return body.items.map((item) => item.title);
}

async function streamLibraryItems() {
  const response = await fetch(`${backendOrigin}/api/library?origin=stream`);
  expect(response.ok).toBeTruthy();
  return (await response.json()) as {
    items: Array<{ title: string; status: string; stream_kind: string | null }>;
  };
}

type E2EEntity = {
  entity_id: number;
  name: string;
  entity_type: string;
  document_count: number;
};

async function searchEntities(query: string) {
  const response = await fetch(
    `${backendOrigin}/api/entities?query=${encodeURIComponent(query)}&limit=50`,
  );
  expect(response.ok).toBeTruthy();
  const groups = (await response.json()) as Array<{
    entity_type: string;
    entities: E2EEntity[];
  }>;
  return groups.flatMap((group) => group.entities);
}

async function entityByExactName(name: string) {
  const entity = (await searchEntities(name)).find((item) => item.name === name);
  if (!entity) throw new Error(`Entity ${JSON.stringify(name)} was not returned by the API.`);
  return entity;
}

async function libraryDocumentByTitle(title: string) {
  const response = await fetch(`${backendOrigin}/api/library`);
  expect(response.ok).toBeTruthy();
  const body = (await response.json()) as { items: Array<{ id: string; title: string }> };
  const document = body.items.find((item) => item.title === title);
  if (!document) throw new Error(`Document ${JSON.stringify(title)} was not returned by the API.`);
  return document;
}

async function documentEntities(documentId: string) {
  const response = await fetch(`${backendOrigin}/api/documents/${documentId}/entities`);
  expect(response.ok).toBeTruthy();
  return (await response.json()) as E2EEntity[];
}

type E2EStream = {
  id: string;
  title: string | null;
  mode: "inbox" | "capture";
  enabled: boolean;
  config?: Record<string, unknown> | null;
  capture_status?: {
    strategy: "starred" | "all";
    label: "Starred / Flagged" | "Capture all mail";
    skipped_count: number;
    pending_count: number;
  } | null;
};

async function streams() {
  const response = await fetch(`${backendOrigin}/api/streams`);
  expect(response.ok).toBeTruthy();
  return (await response.json()) as E2EStream[];
}

async function streamByTitle(title: string) {
  const stream = (await streams()).find((item) => item.title === title);
  if (!stream) {
    throw new Error(`Stream ${JSON.stringify(title)} was not returned by the API.`);
  }
  return stream;
}

async function intelligenceSession(id: string) {
  const response = await fetch(`${backendOrigin}/api/intelligence/sessions/${id}`);
  expect(response.ok).toBeTruthy();
  return (await response.json()) as {
    id: string;
    status: string;
    result: {
      citations: Array<{
        document_id: string;
        title: string;
        section_path: string | null;
        text: string | null;
      }>;
    } | null;
  };
}

test.beforeEach(async ({ context }) => {
  await context.addInitScript(() => {
    if (window.sessionStorage.getItem("__lucid_e2e_reset__") === "1") {
      return;
    }
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.sessionStorage.setItem("__lucid_e2e_reset__", "1");
  });
});

test.afterEach(async ({ page }, testInfo) => {
  if (testInfo.status === testInfo.expectedStatus) {
    return;
  }

  const safeTitle = testInfo.title.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "");
  await saveShot(page, `failure-${safeTitle || "test"}-${testInfo.retry}.png`);
});

test("walks Lucid through deterministic e2e ingestion and review", async ({
  page,
  baseURL,
}) => {
  if (!baseURL) throw new Error("Playwright baseURL is required.");

  await page.goto(baseURL);
  await expect(page.getByRole("heading", { name: "Point Lucid at a backend." })).toBeVisible();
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
  await page.getByRole("button", { name: "Capture", exact: true }).click();
  await expect(page.getByText("Queued for processing.")).toBeVisible();
  await expect(page.getByText("Queued for processing.")).not.toBeVisible();

  await page.locator('input[type="file"]').setInputFiles(uploadFile);
  await expect(page.getByText("Queued for processing.")).toBeVisible();
  await saveShot(page, "03-command-center.png");
  await page.getByRole("button", { name: "Close" }).click();

  await waitForManualDocumentsReady();

  const createStreamResponse = await fetch(`${backendOrigin}/api/streams`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ kind: "rss", url: rssFixtureUrl, title: rssStreamTitle }),
  });
  expect(createStreamResponse.status).toBe(200);
  const rssStream = (await createStreamResponse.json()) as { id: string; title: string };
  expect(rssStream.title).toBe(rssStreamTitle);

  const pollResponse = await fetch(`${backendOrigin}/api/streams/${rssStream.id}/poll`, {
    method: "POST",
  });
  expect(pollResponse.status).toBe(200);
  // Poll queues work asynchronously; the action response may precede completion.
  await expect
    .poll(async () => {
      const response = await fetch(`${backendOrigin}/api/streams`);
      expect(response.status).toBe(200);
      const streams = (await response.json()) as { id: string; last_success_at: string | null }[];
      return streams.find((stream) => stream.id === rssStream.id)?.last_success_at ?? null;
    }, { timeout: 90_000 })
    .not.toBeNull();
  await expect
    .poll(async () => (await streamLibraryItems()).items.find((item) => item.title === rssItemTitle), {
      timeout: 90_000,
    })
    .toMatchObject({ title: rssItemTitle, status: "ready", stream_kind: "rss" });

  await page.goto(`${baseURL}/library`);
  await page.getByRole("tab", { name: "Streams" }).click();
  await expect(page.getByText(rssItemTitle, { exact: true })).toBeVisible();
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
  const askSessionResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/intelligence/sessions") && response.request().method() === "POST",
  );
  await page.getByPlaceholder("Ask a question…").fill("Which field week recorded thermal soak tests?");
  await page.getByRole("button", { name: "Go" }).click();
  const askResponse = await askSessionResponse;
  expect([200, 202]).toContain(askResponse.status());
  const askSession = (await askResponse.json()) as { id: string };
  await expect
    .poll(() => intelligenceSession(askSession.id), { timeout: 90_000 })
    .toMatchObject({ status: "ready" });
  const askResult = (await intelligenceSession(askSession.id)).result;
  const citedFieldResearch = askResult?.citations.find((citation) => citation.title === urlTitle);
  expect(citedFieldResearch).toMatchObject({
    title: urlTitle,
    section_path: null,
  });
  expect(citedFieldResearch?.text).toContain("thermal soak tests");
  await expect(page.getByRole("button", { name: new RegExp(urlTitle) }).first()).toBeVisible();
  await page.getByRole("button", { name: new RegExp(urlTitle) }).first().click();
  const citationDetailPane = page.locator("aside");
  await expect(citationDetailPane.locator("article > header h2")).toHaveText(urlTitle);
  const citationAnchorText = citedFieldResearch?.text?.trim().slice(0, 80);
  expect(citationAnchorText).toBeTruthy();
  const citedPassage = citationDetailPane
    .locator("p")
    .filter({ hasText: citationAnchorText! })
    .first();
  await expect(citedPassage).toBeVisible();
  await expect(citedPassage).toHaveClass(/citation-flash/, { timeout: 2_000 });
  await saveShot(page, "08-intelligence-citation-jump.png");

  await page.getByRole("tab", { name: "Search" }).click();
  await page.getByPlaceholder("Search the corpus…").fill("Apollo Project");
  await page.getByRole("button", { name: "Go", exact: true }).click();
  await expect(page.getByText(/results? found/i)).toBeVisible({ timeout: 60_000 });
  await expect(
    page.locator("main").getByRole("button", { name: new RegExp(urlTitle) }).first(),
  ).toBeVisible();
  await saveShot(page, "08-intelligence.png");

  await page.goto(`${baseURL}/quarantine`);
  const initialQuarantine = await quarantineItems();
  const admittedItem = initialQuarantine.items.find(
    (item) => item.subject === admittedQuarantineSubject,
  );
  const rejectedItem = initialQuarantine.items.find(
    (item) => item.subject === rejectedQuarantineSubject,
  );
  expect(admittedItem).toMatchObject({
    sender: "briefing@apollo.test",
    labels: ["informational", "urgent"],
    scores: { informational: 0.72, urgent: 0.64 },
    decided_by_rule: "seeded:e2e:quarantine-admit",
  });
  expect(rejectedItem).toMatchObject({
    sender: "promotions@apollo.test",
    labels: ["promotional"],
    scores: { promotional: 0.91, informational: 0.09 },
    decided_by_rule: "seeded:e2e:quarantine-reject",
  });
  if (!admittedItem || !rejectedItem) throw new Error("Expected both seeded quarantine items.");

  const admittedRow = page.getByRole("button", { name: new RegExp(admittedQuarantineSubject) });
  await expect(admittedRow).toBeVisible();
  await admittedRow.click();
  const quarantineDetail = page.locator("aside");
  await expect(quarantineDetail.getByRole("heading", { name: admittedQuarantineSubject })).toBeVisible();
  await expect(quarantineDetail.getByText("From:")).toContainText("briefing@apollo.test");
  await expect(quarantineDetail.getByText("Labels")).toBeVisible();
  const labelsSection = quarantineDetail.locator("section").filter({ hasText: "Labels" });
  await expect(labelsSection.getByText("informational", { exact: true })).toBeVisible();
  await expect(labelsSection.getByText("urgent", { exact: true })).toBeVisible();
  await expect(quarantineDetail.getByText("Classifier scores")).toBeVisible();
  await expect(quarantineDetail.getByText("72%", { exact: true })).toBeVisible();
  await expect(quarantineDetail.getByText("64%", { exact: true })).toBeVisible();
  await expect(quarantineDetail.getByText("Message preview")).toBeVisible();
  await expect(quarantineDetail.getByText("seeded:e2e:quarantine-admit", { exact: false })).toBeVisible();
  await saveShot(page, "09-quarantine-review-visible.png");

  const admittedResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/api/quarantine/${admittedItem.ledger_id}/admit`) &&
      response.request().method() === "POST",
  );
  await quarantineDetail.getByRole("button", { name: "Admit (a)" }).click();
  const admitResponse = await admittedResponse;
  expect(admitResponse.status()).toBe(200);
  const admittedDocument = (await admitResponse.json()) as { admitted: boolean; document_id: string };
  expect(admittedDocument.admitted).toBe(true);
  await expect.poll(async () => (await documentDetail(admittedDocument.document_id)).status).toBe("ready");
  expect((await documentDetail(admittedDocument.document_id)).title).toBe(
    admittedQuarantineDocumentTitle,
  );
  await expect.poll(async () => (await quarantineItems()).items.map((item) => item.ledger_id)).not.toContain(
    admittedItem.ledger_id,
  );
  await expect.poll(() => inboxTitles("all")).toEqual(
    expect.arrayContaining([admittedQuarantineDocumentTitle]),
  );
  await expect.poll(() => libraryTitles("stream")).toEqual(
    expect.arrayContaining([admittedQuarantineDocumentTitle]),
  );
  await page.goto(baseURL);
  await expect(page.getByRole("option", { name: admittedQuarantineDocumentTitle })).toBeVisible();
  await page.goto(`${baseURL}/library`);
  await expect(page.getByRole("option", { name: admittedQuarantineDocumentTitle })).toBeVisible();
  await saveShot(page, "10-quarantine-admitted.png");

  await page.goto(`${baseURL}/quarantine`);
  const rejectedRow = page.getByRole("button", { name: new RegExp(rejectedQuarantineSubject) });
  await expect(rejectedRow).toBeVisible();
  await rejectedRow.click();
  const rejectedDetail = page.locator("aside");
  await expect(rejectedDetail.getByRole("heading", { name: rejectedQuarantineSubject })).toBeVisible();
  await rejectedDetail.locator("select").selectOption("spam");
  const rejectedResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/api/quarantine/${rejectedItem.ledger_id}/reject`) &&
      response.request().method() === "POST",
  );
  await rejectedDetail.getByRole("button", { name: "Reject (r)" }).click();
  const rejectResponse = await rejectedResponse;
  expect(rejectResponse.status()).toBe(200);
  expect((await rejectResponse.json()).rejected).toBe(true);
  await expect(page.getByRole("status").filter({ hasText: "Rejected" })).toBeVisible();
  await expect.poll(async () => (await quarantineItems()).items.map((item) => item.ledger_id)).not.toContain(
    rejectedItem.ledger_id,
  );

  const rejectUndo = page.getByRole("status").filter({ hasText: "Rejected" });
  await rejectUndo.getByRole("button", { name: /^Undo/ }).click();
  await expect.poll(async () => (await quarantineItems()).items.map((item) => item.ledger_id)).toContain(
    rejectedItem.ledger_id,
  );
  await expect(page.getByRole("button", { name: new RegExp(rejectedQuarantineSubject) })).toBeVisible();
  await saveShot(page, "11-quarantine-reject-undo.png");

  await page.goto(`${baseURL}/settings`);
  await expect(page.getByRole("heading", { name: "Backend endpoint" })).toBeVisible();
  await expect(page.locator(`input[value="${backendOrigin}"]`)).toBeVisible();
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await expect(page.getByText(/Lucid 0\.1\.1/)).toBeVisible();
  await page.getByRole("button", { name: "Processing" }).click();
  await expect(page.getByText(recoverableFailureTitle)).toBeVisible();
  await saveShot(page, "10-settings.png");
});

test("manages aliases and merges a same-type duplicate through the canonical entity UI", async ({
  page,
  baseURL,
}) => {
  if (!baseURL) throw new Error("Playwright baseURL is required.");

  const canonical = await entityByExactName(canonicalEntityName);
  const duplicate = await entityByExactName(duplicateEntityName);
  expect(canonical.entity_type).toBe("organization");
  expect(duplicate.entity_type).toBe(canonical.entity_type);

  await page.goto(baseURL);
  await page.locator('input[type="url"]').first().fill(backendOrigin);
  await page.getByRole("button", { name: "Connect Backend" }).click();
  await expect(page.getByRole("button", { name: "New Entry" })).toBeVisible();
  await page.goto(`${baseURL}/entities/${canonical.entity_id}`);
  await expect(page.getByRole("heading", { name: "Manage entity" })).toBeVisible();

  const aliasInput = page.getByRole("textbox", { name: "Add alias" });
  await aliasInput.focus();
  await aliasInput.fill(temporaryEntityAlias);
  await page.keyboard.press("Enter");
  const aliasAddedStatus = page.getByRole("status").filter({
    hasText: `${temporaryEntityAlias} was added as an alias.`,
  });
  await expect(aliasAddedStatus).toBeVisible();
  await expect(aliasAddedStatus).toHaveAttribute("aria-live", "polite");
  await expect(aliasInput).toHaveValue("");

  const removeAlias = page.getByRole("button", {
    name: `Remove alias ${temporaryEntityAlias}`,
  });
  await removeAlias.click();
  const removeDialog = page.getByRole("alertdialog");
  await expect(removeDialog).toBeVisible();
  const cancelAliasRemoval = page.getByRole("button", { name: "Cancel alias removal" });
  await expect(cancelAliasRemoval).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  expect(await removeDialog.evaluate((dialog) => dialog.contains(document.activeElement))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(removeDialog).not.toBeVisible();
  await expect(removeAlias).toBeFocused();

  await removeAlias.click();
  await page.getByRole("button", { name: `Confirm remove alias ${temporaryEntityAlias}` }).click();
  const aliasRemovedStatus = page.getByRole("status").filter({
    hasText: `${temporaryEntityAlias} was removed.`,
  });
  await expect(aliasRemovedStatus).toBeVisible();
  await expect(aliasRemovedStatus).toHaveAttribute("aria-live", "polite");
  await expect(removeAlias).not.toBeVisible();

  await page.goto(`${baseURL}/entities/${duplicate.entity_id}`);
  const mergeTrigger = page.getByRole("button", { name: "Merge into…" });
  await mergeTrigger.click();
  const mergeDialog = page.getByRole("dialog", {
    name: `Merge ${duplicateEntityName} into another entity`,
  });
  const targetSearch = page.getByRole("textbox", { name: "Search merge targets" });
  await expect(targetSearch).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  expect(await mergeDialog.evaluate((dialog) => dialog.contains(document.activeElement))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(mergeDialog).not.toBeVisible();
  await expect(mergeTrigger).toBeFocused();

  await mergeTrigger.click();
  await targetSearch.fill(canonicalEntityName);
  const confirmMerge = page.getByRole("button", {
    name: `Merge ${duplicateEntityName} into selected entity`,
  });
  await expect(confirmMerge).toBeDisabled();
  await page.keyboard.press("Enter");
  await expect(confirmMerge).toBeDisabled();
  await page.getByRole("radio", { name: new RegExp(canonicalEntityName) }).check();
  await expect(confirmMerge).toBeEnabled();
  await expect(page.getByTestId("merge-summary")).toContainText(
    `${duplicateEntityName} → ${canonicalEntityName}`,
  );
  await confirmMerge.click();

  await expect(page).toHaveURL(new RegExp(`/entities/${canonical.entity_id}$`));
  const mergeStatus = page.getByRole("status").filter({
    hasText: `${duplicateEntityName} was merged into ${canonicalEntityName}.`,
  });
  await expect(mergeStatus).toBeVisible();
  await expect(mergeStatus).toHaveAttribute("aria-live", "polite");
  await expect(page.getByText(canonicalEntityDocumentTitle)).toBeVisible();
  await expect(page.getByText(duplicateEntityDocumentTitle)).toBeVisible();
  await expect(page.getByText(overlapEntityDocumentTitle)).toBeVisible();

  const overlapDocument = await libraryDocumentByTitle(overlapEntityDocumentTitle);
  await expect.poll(() => documentEntities(overlapDocument.id)).toEqual([
    expect.objectContaining({
      entity_id: canonical.entity_id,
      name: canonicalEntityName,
      // The document-entity endpoint retains its existing EntityModel contract:
      // document_count represents this document's mention count in this context.
      document_count: 5,
    }),
  ]);

  await page.goto(`${baseURL}/entities/${duplicate.entity_id}`);
  await expect(page).toHaveURL(new RegExp(`/entities/${canonical.entity_id}$`));
  await expect(page.getByRole("status")).toContainText(
    `${duplicateEntityName} was merged into ${canonicalEntityName}.`,
  );

  await page.goto(`${baseURL}/graph`);
  await page.getByPlaceholder("Search entities…").fill(duplicateEntityName);
  const canonicalSearchRows = page.locator("main").getByRole("link", {
    name: new RegExp(canonicalEntityName),
  });
  await expect(canonicalSearchRows).toHaveCount(1);
  expect(await searchEntities(duplicateEntityName)).toEqual([
    expect.objectContaining({ entity_id: canonical.entity_id, name: canonicalEntityName }),
  ]);
  await saveShot(page, "15-entity-merge-canonical.png");
});

test("configures selective email capture safely through setup and settings", async ({ page, baseURL }) => {
  if (!baseURL) throw new Error("Playwright baseURL is required.");

  await page.goto(baseURL);
  await page.locator('input[type="url"]').first().fill(backendOrigin);
  await page.getByRole("button", { name: "Connect Backend" }).click();
  await expect(page.getByRole("button", { name: "New Entry" })).toBeVisible();

  await page.getByRole("button", { name: "New Entry" }).click();
  await page.getByRole("button", { name: /Email Capture selected IMAP mail/ }).click();
  await expect(page.getByRole("heading", { name: "Email" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Starred / Flagged" })).toBeChecked();
  await expect(page.getByText("Starred / Flagged uses only the standard IMAP")).toBeVisible();
  await page.getByRole("textbox", { name: "Host" }).fill("imap.setup.e2e.test");
  await page.getByRole("spinbutton", { name: "Port" }).fill("993");
  await page.getByRole("textbox", { name: "Username" }).fill("setup@apollo.test");
  await page.getByLabel("Password").fill("only-in-request-secret");
  await page.getByRole("textbox", { name: "Watched mailboxes" }).fill("INBOX, Knowledge");

  const createResponse = page.waitForResponse(
    (response) =>
      response.url() === `${backendOrigin}/api/streams/email` && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Initialize Stream" }).click();
  const created = await createResponse;
  expect(created.status()).toBe(200);
  const createdStream = (await created.json()) as E2EStream;
  expect(createdStream.config).toMatchObject({
    email_capture: { strategy: "starred" },
    mailboxes: ["INBOX", "Knowledge"],
  });
  expect(JSON.stringify(createdStream)).not.toMatch(/password|secret|ciphertext/i);
  // Successful validated setup returns to Command Center's source overview.
  await expect(page.getByRole("heading", { name: "Data Streams" })).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();

  await page.goto(`${baseURL}/settings?tab=sources`);
  await expect(page.getByRole("heading", { name: "Subscriptions" })).toBeVisible();
  const createdCard = page.locator("li").filter({ hasText: "setup@apollo.test" });
  await expect(createdCard.getByText("Starred / Flagged", { exact: true })).toBeVisible();
  await expect(createdCard).toContainText("setup@apollo.test · INBOX, Knowledge");
  await expect(createdCard).not.toContainText("only-in-request-secret");

  const seededCard = page.locator("li").filter({ hasText: "Launch Mailbox" });
  const seededStatus = seededCard.getByLabel("Email capture status");
  await expect(seededStatus.getByText("Starred / Flagged", { exact: true })).toBeVisible();
  await expect(seededStatus).toContainText("1 skipped · 0 pending");
  await expect(seededStatus).toContainText("Oldest recheck");
  await seededStatus.getByRole("button", { name: "Edit capture mode" }).click();
  await expect(seededStatus.getByRole("radio", { name: "Starred / Flagged" })).toBeChecked();
  await seededStatus.getByRole("radio", { name: "Capture all mail" }).check();
  await expect(seededStatus.getByRole("status")).toContainText(
    "This will capture the skipped backlog gradually.",
  );

  const seeded = await streamByTitle("Launch Mailbox");
  const updateResponse = page.waitForResponse(
    (response) =>
      response.url() === `${backendOrigin}/api/streams/${seeded.id}/email-capture` &&
      response.request().method() === "PATCH",
  );
  await seededStatus.getByRole("button", { name: "Confirm capture all mail" }).click();
  const updated = await updateResponse;
  expect(updated.status()).toBe(200);
  const updatedStream = (await updated.json()) as E2EStream;
  expect(updatedStream.capture_status).toMatchObject({
    strategy: "all",
    skipped_count: 0,
    pending_count: 1,
  });
  expect(JSON.stringify(updatedStream.config)).not.toMatch(/password|secret|ciphertext/i);
  expect(JSON.stringify(updatedStream)).not.toContain("only-in-request-secret");
  await expect(seededStatus.getByText("Capture all mail", { exact: true })).toBeVisible();
  await expect(seededStatus).toContainText("0 skipped · 1 pending");

  await page.reload();
  await expect(page.getByRole("heading", { name: "Subscriptions" })).toBeVisible();
  await expect(seededCard.getByText("Capture all mail", { exact: true })).toBeVisible();
  await expect(seededCard).toContainText("0 skipped · 1 pending");
  await expect(createdCard.getByText("Starred / Flagged", { exact: true })).toBeVisible();
  await expect(createdCard).toContainText("setup@apollo.test · INBOX, Knowledge");
  await expect(createdCard).not.toContainText("only-in-request-secret");
  const persistedCreatedStream = await streamByTitle("setup@apollo.test");
  expect(persistedCreatedStream.config).toMatchObject({
    email_capture: { strategy: "starred" },
    mailboxes: ["INBOX", "Knowledge"],
  });
  expect(JSON.stringify(persistedCreatedStream)).not.toMatch(/password|secret|ciphertext/i);
  await saveShot(page, "14-selective-email-capture-settings.png");
});

test("persists theme and backend settings across browser reload", async ({ page, baseURL }) => {
  if (!baseURL) throw new Error("Playwright baseURL is required.");

  const launchMailboxTitle = "Launch Mailbox";
  const originalStream = await streamByTitle(launchMailboxTitle);
  let restorationError: string | null = null;

  try {
    await page.goto(baseURL);
    await expect(page.getByRole("heading", { name: "Point Lucid at a backend." })).toBeVisible();
    await page.locator('input[type="url"]').first().fill(backendOrigin);
    const bootstrapResponse = page.waitForResponse(
      (response) =>
        response.url() === `${backendOrigin}/api/bootstrap` && response.request().method() === "GET",
    );
    await page.getByRole("button", { name: "Connect Backend" }).click();
    expect((await bootstrapResponse).status()).toBe(200);
    await expect(page.getByRole("button", { name: "New Entry" })).toBeVisible();

    await page.reload();
    await expect(page.getByRole("button", { name: "New Entry" })).toBeVisible();
    await page.goto(`${baseURL}/settings`);
    await expect(page.getByRole("heading", { name: "Backend endpoint" })).toBeVisible();
    await expect(page.locator(`input[value="${backendOrigin}"]`)).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => window.localStorage.getItem("lucid-backend-origin")))
      .toBe(backendOrigin);

    await page.getByRole("button", { name: "Appearance", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Theme", exact: true })).toBeVisible();
    await page.locator('label[for="theme-sage-ledger"]').click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "sage-ledger");
    await expect
      .poll(() => page.evaluate(() => window.localStorage.getItem("lucid-theme-id")))
      .toBe("sage-ledger");

    await page.locator('label[for="reader-font-size-large"]').click();
    await page.locator('label[for="reader-text-width-narrow"]').click();
    await page.locator('label[for="reader-spacing-relaxed"]').click();
    await expect
      .poll(() =>
        page.evaluate(() => JSON.parse(window.localStorage.getItem("lucid-reader-preferences") ?? "null")),
      )
      .toEqual({
        version: 1,
        values: { fontSize: "large", textWidth: "narrow", spacing: "relaxed" },
      });

    await page.reload();
    await expect(page.getByRole("heading", { name: "Theme", exact: true })).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "sage-ledger");
    await expect(page.locator("#theme-sage-ledger")).toBeChecked();
    await expect(page.locator("#reader-font-size-large")).toBeChecked();
    await expect(page.locator("#reader-text-width-narrow")).toBeChecked();
    await expect(page.locator("#reader-spacing-relaxed")).toBeChecked();
    await saveShot(page, "16-reader-settings.png");

    await page.goto(`${baseURL}/library`);
    await page.locator("main").getByRole("option", { name: urlTitle }).click();
    const reader = page.locator("[data-reader-content]");
    await expect(reader).toHaveAttribute("data-reader-font-size", "large");
    await expect(reader).toHaveAttribute("data-reader-text-width", "narrow");
    await expect(reader).toHaveAttribute("data-reader-spacing", "relaxed");
    await expect(reader.locator(".reader-prose")).toHaveCSS("font-size", "18px");

    await page.setViewportSize({ width: 390, height: 844 });
    const mobileDetail = page.locator("aside").filter({ has: page.getByText("Full Article") });
    await expect(mobileDetail).toBeVisible();
    const mobileBounds = await mobileDetail.boundingBox();
    expect(mobileBounds).not.toBeNull();
    expect(mobileBounds!.x + mobileBounds!.width).toBeLessThanOrEqual(390);
    await expect(page.getByRole("separator", { name: "Resize detail panel" })).toHaveCount(0);
    await expect(mobileDetail.getByRole("button", { name: "Back to list" })).toBeVisible();
    await saveShot(page, "17-reader-mobile.png");
    await mobileDetail.getByRole("button", { name: "Back to list" }).click();
    await expect(page).not.toHaveURL(/selected=/);
    await expect(mobileDetail).toHaveCount(0);
    await page.setViewportSize({ width: 1440, height: 1100 });

    await page.goto(`${baseURL}/settings?tab=sources`);
    await expect(page.getByRole("heading", { name: "Subscriptions" })).toBeVisible();
    const launchMailbox = page.locator("li").filter({ hasText: launchMailboxTitle });
    const inboxModeSwitch = launchMailbox.getByRole("switch", { name: "Inbox mode" });
    await expect(inboxModeSwitch).toBeChecked();

    const updateResponse = page.waitForResponse(
      (response) =>
        response.url() === `${backendOrigin}/api/streams/${originalStream.id}` &&
        response.request().method() === "PATCH",
    );
    await inboxModeSwitch.click();
    const updatedResponse = await updateResponse;
    expect(updatedResponse.status()).toBe(200);
    await expect.poll(() => streamByTitle(launchMailboxTitle)).toMatchObject({ mode: "capture" });

    await page.reload();
    await expect(page.getByRole("heading", { name: "Subscriptions" })).toBeVisible();
    await expect(
      page.locator("li").filter({ hasText: launchMailboxTitle }).getByRole("switch", { name: "Inbox mode" }),
    ).not.toBeChecked();
    await expect.poll(() => streamByTitle(launchMailboxTitle)).toMatchObject({ mode: "capture" });
    await saveShot(page, "12-settings-persistence.png");
  } finally {
    const currentStream = await streamByTitle(launchMailboxTitle);
    if (currentStream.mode !== originalStream.mode) {
      const response = await fetch(`${backendOrigin}/api/streams/${originalStream.id}`, {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ mode: originalStream.mode }),
      });
      if (!response.ok) {
        restorationError = `Failed to restore ${launchMailboxTitle} mode: ${response.status}`;
      }
    }
  }

  if (restorationError) {
    throw new Error(restorationError);
  }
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
