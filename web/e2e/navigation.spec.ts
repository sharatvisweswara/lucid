import { expect, test } from "playwright/test";

// Run against the synthetic client only, never the user's corpus:
// E2E_NAVIGATION_MOCK=1 PLAYWRIGHT_BASE_URL=http://127.0.0.1:4178 npm run test:e2e -- navigation.spec.ts
// Start preview with VITE_DATA_CLIENT=mock npm run dev -- --host 127.0.0.1 --port 4178.
test.skip(process.env.E2E_NAVIGATION_MOCK !== "1", "Requires the synthetic mock client");

for (const mac of [true, false]) {
  test(`back navigation, browser history and shortcut (${mac ? "macOS" : "Windows/Linux"})`, async ({ page }) => {
    await page.addInitScript((platform) => Object.defineProperty(navigator, "platform", { get: () => platform }), mac ? "MacIntel" : "Win32");
    const errors: string[] = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });
    // An unrelated earlier browser entry must not enable the app's back control.
    await page.goto("/favicon.svg");
    await page.goto("/library?selected=b2000001-0000-4000-8000-000000000002&category=research");
    const back = page.getByRole("button", { name: "Go back", exact: true });
    await expect(back).toHaveAttribute("aria-disabled", "true");
    await expect(back).toHaveAttribute("aria-keyshortcuts", mac ? "Meta+[" : "Alt+ArrowLeft");
    await expect(page.locator("aside").getByRole("heading", { name: "Hybrid retrieval patterns in production RAG systems", exact: true })).toBeVisible();
    await back.focus();
    await expect(back).toBeFocused();
    await expect(page.getByRole("tooltip")).toContainText(mac ? "Command+[" : "Alt+Left");
    const initial = page.url();
    await page.keyboard.press(mac ? "Meta+[" : "Alt+ArrowLeft");
    await expect(page).toHaveURL(initial);
    // Use normal shell links, then select a record and follow a contextual link.
    await page.getByRole("link", { name: "Inbox", exact: true }).first().click();
    const inbox = page.url();
    await page.getByText("Hybrid retrieval patterns in production RAG systems", { exact: true }).first().click();
    await expect(page).toHaveURL(/selected=b2000001-0000-4000-8000-000000000002/);
    const record = page.url();
    const related = page.locator("aside").getByRole("button").filter({ hasText: "Both discuss hybrid retrieval" });
    await related.click();
    await expect(page).toHaveURL(/selected=b2000001-0000-4000-8000-000000000011/);
    await expect(page.locator("aside").getByRole("heading", { name: "Deep dive: personal knowledge engines", exact: true })).toBeVisible();
    await back.focus();
    await page.keyboard.press(mac ? "Meta+[" : "Alt+ArrowLeft");
    await expect(page).toHaveURL(record);
    await back.click();
    await expect(page).toHaveURL(inbox);
    await page.goBack();
    await expect(page).toHaveURL(initial);
    await expect(back).toHaveAttribute("aria-disabled", "true");
    await page.goForward();
    await expect(page).toHaveURL(inbox);
    // Closed, force-mounted Command Center must not swallow chords; an open one must.
    await page.getByRole("button", { name: "New Entry", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Command Center" });
    await expect(dialog).toBeVisible();
    // Synthetic dispatch tests our handler without invoking browser defaults in an overlay.
    const prevented = await dialog.evaluate((element, isMac) => {
      const event = new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: isMac ? "[" : "ArrowLeft", metaKey: isMac, altKey: !isMac });
      element.dispatchEvent(event);
      return event.defaultPrevented;
    }, mac);
    expect(prevented).toBe(false);
    await expect(page).toHaveURL(inbox);
    await dialog.getByRole("button", { name: "Close", exact: true }).click();
    await back.focus();
    await page.keyboard.press(mac ? "Meta+[" : "Alt+ArrowLeft");
    await expect(page).toHaveURL(initial);
    if (process.env.E2E_NAVIGATION_SCREENSHOT_DIR) {
      await page.screenshot({ path: `${process.env.E2E_NAVIGATION_SCREENSHOT_DIR}/back-${mac ? "mac" : "windows"}-desktop.png` });
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(back).toBeVisible();
    expect(errors).toEqual([]);
    expect(await page.title()).toContain("Lucid");
    await expect(page.locator("vite-error-overlay")).toHaveCount(0);
    if (process.env.E2E_NAVIGATION_SCREENSHOT_DIR) {
      await page.screenshot({ path: `${process.env.E2E_NAVIGATION_SCREENSHOT_DIR}/back-${mac ? "mac" : "windows"}-mobile.png` });
    }
  });
}
