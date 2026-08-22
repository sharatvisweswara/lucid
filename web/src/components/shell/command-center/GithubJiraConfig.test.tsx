// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mockDataClient, setActiveDataClient } from "@/data";
import type { DataClient } from "@/data";
import { ConnectorConfigView } from "./ConnectorConfigView";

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

function inputFor(container: HTMLElement, label: string) {
  return Array.from(container.querySelectorAll("label"))
    .find((item) => item.textContent?.includes(label))
    ?.querySelector<HTMLInputElement>("input");
}

const stream = {
  id: "stream-1", kind: "github", mode: "capture", url: "https://github.com/octo-org/repository",
  title: "octo-org/repository", enabled: true, poll_interval_seconds: 3600, last_polled_at: null,
  last_success_at: null, consecutive_failures: 0, last_error: null, created_at: "2026-08-01T00:00:00Z", config: {},
} as const;

describe("GitHub and Jira connector setup", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    setActiveDataClient(mockDataClient);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("submits GitHub owner and repository as the backend owner_repo payload", async () => {
    const addGithubStream = vi.fn().mockResolvedValue(stream);
    const onIngested = vi.fn();
    setActiveDataClient({ ...mockDataClient, addGithubStream } as DataClient);
    const { container } = render(<ConnectorConfigView kind="github" onBack={vi.fn()} onIngested={onIngested} />);

    expect(inputFor(container, "Owner")?.required).toBe(true);
    expect(inputFor(container, "Repository")?.required).toBe(true);
    expect(inputFor(container, "Personal access token")?.type).toBe("password");
    await act(async () => {
      setInputValue(inputFor(container, "Owner")!, "octo-org");
      setInputValue(inputFor(container, "Repository")!, "repository");
      setInputValue(inputFor(container, "Personal access token")!, "secret-token");
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
      await Promise.resolve();
    });

    expect(addGithubStream).toHaveBeenCalledWith({ owner_repo: "octo-org/repository", token: "secret-token" });
    expect(onIngested).toHaveBeenCalledOnce();
    expect(inputFor(container, "Personal access token")?.value).toBe("");
  });

  it("focuses an accessible GitHub API error and redacts a token echoed by the API", async () => {
    const addGithubStream = vi.fn().mockRejectedValue({ code: "INVALID_TOKEN", message: "GitHub rejected secret-token" });
    setActiveDataClient({ ...mockDataClient, addGithubStream } as DataClient);
    const { container } = render(<ConnectorConfigView kind="github" onBack={vi.fn()} onIngested={vi.fn()} />);

    await act(async () => {
      setInputValue(inputFor(container, "Owner")!, "octo-org");
      setInputValue(inputFor(container, "Repository")!, "repository");
      setInputValue(inputFor(container, "Personal access token")!, "secret-token");
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
      await Promise.resolve();
    });

    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain("GitHub rejected [redacted]");
    expect(alert?.textContent).not.toContain("secret-token");
    expect(document.activeElement).toBe(alert);
  });

  it("validates required Jira fields before sending a request", async () => {
    const addJiraStream = vi.fn();
    setActiveDataClient({ ...mockDataClient, addJiraStream } as DataClient);
    const { container } = render(<ConnectorConfigView kind="jira" onBack={vi.fn()} onIngested={vi.fn()} />);

    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
    });

    expect(addJiraStream).not.toHaveBeenCalled();
    expect(container.querySelector('[role="alert"]')?.textContent).toContain("Site URL, project, email, and token are required.");
    expect(document.activeElement).toBe(inputFor(container, "Site URL"));
  });

  it("submits optional Jira JQL only when supplied", async () => {
    const addJiraStream = vi.fn().mockResolvedValue({ ...stream, kind: "jira" });
    const onIngested = vi.fn();
    setActiveDataClient({ ...mockDataClient, addJiraStream } as DataClient);
    const { container } = render(<ConnectorConfigView kind="jira" onBack={vi.fn()} onIngested={onIngested} />);

    expect(inputFor(container, "JQL (optional)")?.required).toBe(false);
    await act(async () => {
      setInputValue(inputFor(container, "Site URL")!, "https://team.atlassian.net");
      setInputValue(inputFor(container, "Project")!, "HERM");
      setInputValue(inputFor(container, "Email")!, "ada@example.com");
      setInputValue(inputFor(container, "API token")!, "jira-secret");
      setInputValue(inputFor(container, "JQL (optional)")!, "project = HERM");
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
      await Promise.resolve();
    });

    expect(addJiraStream).toHaveBeenCalledWith({
      site_url: "https://team.atlassian.net", project: "HERM", email: "ada@example.com", token: "jira-secret", jql: "project = HERM",
    });
    expect(onIngested).toHaveBeenCalledOnce();
  });
});
