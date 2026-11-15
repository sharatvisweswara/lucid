// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConnectorConfigView } from "./ConnectorConfigView";
import { EmailCaptureEditor } from "@/components/streams/EmailCaptureEditor";
import { mockDataClient, setActiveDataClient } from "@/data";
import type { DataClient, Stream } from "@/data";

function render(node: React.ReactNode) {
  const container = document.createElement("div");
  const root: Root = createRoot(container);
  document.body.append(container);
  act(() => {
    root.render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
  });
  return { container, root };
}

function setInputValue(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

const emailStream: Stream = {
  id: "email-1",
  kind: "email",
  mode: "capture",
  url: "imap://imap.example.com",
  title: "ada@example.com",
  enabled: true,
  poll_interval_seconds: 3600,
  last_polled_at: null,
  last_success_at: null,
  consecutive_failures: 0,
  last_error: null,
  created_at: "2026-08-01T00:00:00Z",
  config: { username: "ada@example.com", mailboxes: ["INBOX"] },
  capture_status: {
    strategy: "starred",
    label: "Starred / Flagged",
    skipped_count: 3,
    pending_count: 1,
    oldest_skipped_checked_at: "2026-08-01T00:00:00Z",
    most_recent_signal_matched_at: "2026-08-02T00:00:00Z",
  },
};

describe("Email capture controls", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    setActiveDataClient(mockDataClient);
  });

  afterEach(async () => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("renders an accessible, two-choice Email connector with Starred selected by default", () => {
    const { container } = render(
      <ConnectorConfigView kind="email" onBack={vi.fn()} onIngested={vi.fn()} />,
    );

    const fieldset = container.querySelector("fieldset");
    expect(fieldset?.textContent).toContain("Capture mode");
    const radios = container.querySelectorAll<HTMLInputElement>('input[type="radio"]');
    expect(radios).toHaveLength(2);
    expect(radios[0]?.value).toBe("starred");
    expect(radios[0]?.checked).toBe(true);
    expect(radios[1]?.value).toBe("all");
    expect(container.textContent).toContain("standard IMAP \\Flagged system flag");
    expect(container.querySelector('input[type="password"]')?.getAttribute("autocomplete")).toBe(
      "new-password",
    );
    for (const label of ["Host", "Username", "Password"]) {
      const input = Array.from(container.querySelectorAll("label")).find((item) =>
        item.textContent?.includes(label),
      )?.querySelector("input");
      expect(input?.required).toBe(true);
    }
  });

  it("retains the password in memory, announces validation errors, and focuses the first invalid field", async () => {
    const addEmail = vi.fn();
    setActiveDataClient({ ...mockDataClient, addEmailStream: addEmail } as DataClient);
    const { container } = render(
      <ConnectorConfigView kind="email" onBack={vi.fn()} onIngested={vi.fn()} />,
    );
    const fields = container.querySelectorAll<HTMLInputElement>("input");
    const [host, , , password] = fields;

    await act(async () => {
      setInputValue(password!, "secret");
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
    });

    expect(addEmail).not.toHaveBeenCalled();
    expect(password?.value).toBe("secret");
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "Host, username, and password are required.",
    );
    expect(document.activeElement).toBe(host);
  });

  it("lets the API supply the configured backfill default during Email setup", async () => {
    const addEmail = vi.fn().mockResolvedValue(emailStream);
    setActiveDataClient({ ...mockDataClient, addEmailStream: addEmail } as DataClient);
    const { container } = render(
      <ConnectorConfigView kind="email" onBack={vi.fn()} onIngested={vi.fn()} />,
    );
    const fields = container.querySelectorAll<HTMLInputElement>("input");
    const [host, , username, password] = fields;

    await act(async () => {
      setInputValue(host!, "imap.example.com");
      setInputValue(username!, "ada@example.com");
      setInputValue(password!, "secret");
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
      await Promise.resolve();
    });

    expect(addEmail).toHaveBeenCalledWith({
      host: "imap.example.com",
      port: 993,
      username: "ada@example.com",
      password: "secret",
      mailboxes: "INBOX",
      email_capture: { strategy: "starred" },
    });
  });

  it("retains correction fields and announces an Email connector submission failure", async () => {
    const rejected = vi.fn().mockRejectedValue({ code: "BAD_HOST", message: "Could not connect" });
    setActiveDataClient({ ...mockDataClient, addEmailStream: rejected } as DataClient);
    const { container } = render(
      <ConnectorConfigView kind="email" onBack={vi.fn()} onIngested={vi.fn()} />,
    );
    const fields = container.querySelectorAll<HTMLInputElement>("input");
    const [host, , username, password] = fields;
    await act(async () => {
      setInputValue(host!, "imap.example.com");
      setInputValue(username!, "ada@example.com");
      setInputValue(password!, "secret");
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
      await Promise.resolve();
    });

    expect(rejected).toHaveBeenCalledOnce();
    expect(host?.value).toBe("imap.example.com");
    expect(password?.value).toBe("secret");
    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain("Could not connect");
    expect(document.activeElement).toBe(alert);
  });

  it("warns and requires confirmation before switching a starred stream to capture all", async () => {
    const update = vi.fn().mockResolvedValue({ ...emailStream, capture_status: { ...emailStream.capture_status!, strategy: "all", label: "Capture all mail" } });
    setActiveDataClient({ ...mockDataClient, updateEmailCapture: update } as DataClient);
    const { container } = render(<EmailCaptureEditor stream={emailStream} />);

    expect(container.textContent).toContain("3 skipped · 1 pending");
    expect(container.textContent).toContain("Oldest recheck");

    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[aria-label="Edit capture mode"]')!.click();
    });
    await act(async () => {
      container.querySelector<HTMLInputElement>('input[value="all"]')!.click();
    });
    expect(container.textContent).toContain("This will capture the skipped backlog gradually.");
    expect(update).not.toHaveBeenCalled();

    await act(async () => {
      Array.from(container.querySelectorAll<HTMLButtonElement>("button"))
        .find((button) => button.textContent === "Cancel")!
        .click();
    });
    expect(update).not.toHaveBeenCalled();
    expect(container.textContent).not.toContain("This will capture the skipped backlog gradually.");

    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[aria-label="Edit capture mode"]')!.click();
    });
    await act(async () => {
      container.querySelector<HTMLInputElement>('input[value="all"]')!.click();
    });
    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(update).toHaveBeenCalledWith("email-1", { strategy: "all" });
  });

  it("announces and focuses a capture-mode update error without asking for credentials", async () => {
    const update = vi
      .fn()
      .mockRejectedValue({ code: "UNAVAILABLE", message: "Could not update capture mode" });
    setActiveDataClient({ ...mockDataClient, updateEmailCapture: update } as DataClient);
    const { container } = render(<EmailCaptureEditor stream={emailStream} />);

    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[aria-label="Edit capture mode"]')!.click();
    });
    await act(async () => {
      container.querySelector<HTMLInputElement>('input[value="all"]')!.click();
    });
    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(update).toHaveBeenCalledWith("email-1", { strategy: "all" });
    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain("Could not update capture mode");
    expect(document.activeElement).toBe(alert);
  });
});
