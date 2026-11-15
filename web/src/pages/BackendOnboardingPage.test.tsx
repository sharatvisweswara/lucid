// @vitest-environment jsdom

import { act, StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mockDataClient } from "@/data";
import {
  BackendConnectionError,
  BackendRuntimeContext,
  DEFAULT_BACKEND_ORIGIN,
  useBackendRuntime,
  type BackendRuntimeValue,
} from "@/data/runtime-context";
import type { Bootstrap } from "@/data/types";
import { BackendRuntimeProvider } from "@/data/runtime";
import { BackendOnboardingPage } from "./BackendOnboardingPage";

const bootstrap: Bootstrap = {
  product_name: "Hermione",
  backend_version: "0.1.0",
  api_version: "2026-06-16",
  capabilities: {
    triage: true,
    handled_state: true,
    dev_streams: false,
    graph_viz: false,
  },
  supported_stream_kinds: ["rss"],
};

function runtime(overrides: Partial<BackendRuntimeValue> = {}): BackendRuntimeValue {
  return {
    mode: "http",
    backendOrigin: null,
    endpointKey: "unset",
    connectionState: "needs_setup",
    connectionError: null,
    dataClient: mockDataClient,
    setBackendOrigin: vi.fn().mockResolvedValue(bootstrap),
    clearBackendOrigin: vi.fn(),
    testBackendOrigin: vi.fn().mockResolvedValue(bootstrap),
    retryBackendOrigin: vi.fn().mockResolvedValue(bootstrap),
    ...overrides,
  };
}

function renderPage(value: BackendRuntimeValue): { root: Root; container: HTMLDivElement } {
  const container = document.createElement("div");
  const root = createRoot(container);
  document.body.appendChild(container);
  act(() => {
    root.render(
      <BackendRuntimeContext.Provider value={value}>
        <BackendOnboardingPage />
      </BackendRuntimeContext.Provider>,
    );
  });
  return { root, container };
}

describe("BackendOnboardingPage", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  });

  afterEach(() => {
    document.body.innerHTML = "";
    window.localStorage.clear();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders an accessible form and focuses the origin input", () => {
    const { root, container } = renderPage(runtime());
    const input = container.querySelector<HTMLInputElement>("#backend-origin");
    const form = container.querySelector("form");

    expect(form).toBeTruthy();
    expect(container.querySelector('label[for="backend-origin"]')?.textContent).toBe(
      "Backend Origin",
    );
    expect(input?.getAttribute("aria-describedby")).toBe(
      "backend-origin-help backend-origin-error",
    );
    expect(document.activeElement).toBe(input);
    expect(container.querySelector('button[type="submit"]')?.textContent).toContain(
      "Connect Backend",
    );
    act(() => root.unmount());
  });

  it("submits the origin through the runtime and exposes checking state", async () => {
    let resolve!: (value: Bootstrap) => void;
    const setBackendOrigin = vi.fn(
      () => new Promise<Bootstrap>((done) => {
        resolve = done;
      }),
    );
    const { root, container } = renderPage(runtime({ setBackendOrigin }));
    const button = container.querySelector<HTMLButtonElement>('button[type="submit"]')!;

    act(() => button.click());
    expect(setBackendOrigin).toHaveBeenCalledWith(DEFAULT_BACKEND_ORIGIN);
    expect(button.disabled).toBe(true);
    expect(button.textContent).toContain("Checking");

    await act(async () => resolve(bootstrap));
    expect(button.disabled).toBe(false);
    act(() => root.unmount());
  });

  it("announces a connection failure and focuses the alert", async () => {
    const setBackendOrigin = vi.fn().mockRejectedValue(
      new BackendConnectionError(
        "incompatible_backend",
        "incompatible",
        "This URL did not return a Hermione backend.",
      ),
    );
    const { root, container } = renderPage(runtime({ setBackendOrigin }));

    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
    });

    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain("This URL did not return a Hermione backend.");
    expect(document.activeElement).toBe(alert);
    expect(container.querySelector<HTMLInputElement>("#backend-origin")?.getAttribute("aria-invalid")).toBe(
      "true",
    );
    act(() => root.unmount());
  });

  it.each(["offline", "incompatible"])("offers Retry after a saved %s backend fails under StrictMode", async (failure) => {
    const savedOrigin = "http://localhost:8000";
    window.localStorage.setItem("hermione-backend-origin", savedOrigin);
    const fetchMock = vi.fn().mockImplementation(() => failure === "offline"
      ? Promise.reject(new TypeError("offline"))
      : Promise.resolve(new Response(JSON.stringify({ ...bootstrap, api_version: "unsupported" }))));
    vi.stubGlobal("fetch", fetchMock);
    function ConnectionGate() {
      const { connectionState } = useBackendRuntime();
      return connectionState === "connected" ? <h1>Connected app</h1> : <BackendOnboardingPage />;
    }
    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    act(() => root.render(
      <StrictMode><BackendRuntimeProvider><ConnectionGate /></BackendRuntimeProvider></StrictMode>,
    ));
    expect(container.querySelector<HTMLButtonElement>("button")?.disabled).toBe(true);
    expect(container.textContent).toContain("Checking backend…");
    await act(async () => { await Promise.resolve(); });

    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain(failure === "offline" ? "could not reach" : "unsupported API version");
    expect(document.activeElement).toBe(alert);
    expect(container.querySelector<HTMLInputElement>("#backend-origin")?.value).toBe(savedOrigin);
    const retry = container.querySelector<HTMLButtonElement>('button[type="submit"]')!;
    expect(retry.textContent).toBe("Retry Connection");
    expect(retry.disabled).toBe(false);

    fetchMock.mockImplementation(() => Promise.resolve(new Response(JSON.stringify(bootstrap))));
    await act(async () => retry.click());
    expect(container.querySelector("h1")?.textContent).toBe("Connected app");
    expect(window.localStorage.getItem("hermione-backend-origin")).toBe(savedOrigin);
    act(() => root.unmount());
    container.remove();
  });
});
