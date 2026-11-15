// @vitest-environment jsdom

import { act, StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useBackendRuntime, type BackendRuntimeValue } from "./runtime-context";
import { BackendRuntimeProvider } from "./runtime";

const bootstrap = {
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

function response(status = 200, body: unknown = bootstrap): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function RuntimeProbe({ onValue }: { onValue: (value: BackendRuntimeValue) => void }) {
  onValue(useBackendRuntime());
  return null;
}

function renderRuntime(onValue: (value: BackendRuntimeValue) => void, strict = false): {
  root: Root;
  unmount: () => Promise<void>;
} {
  const container = document.createElement("div");
  const root = createRoot(container);
  document.body.appendChild(container);
  act(() => {
    const provider = (
      <BackendRuntimeProvider>
        <RuntimeProbe onValue={onValue} />
      </BackendRuntimeProvider>
    );
    root.render(strict ? <StrictMode>{provider}</StrictMode> : provider);
  });
  return {
    root,
    unmount: async () => {
      await act(async () => root.unmount());
      container.remove();
    },
  };
}

describe("BackendRuntimeProvider", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    document.body.innerHTML = "";
  });

  it("starts in setup and persists only after a successful bootstrap", async () => {
    const fetchMock = vi.fn().mockResolvedValue(response());
    vi.stubGlobal("fetch", fetchMock);
    let runtime!: BackendRuntimeValue;
    const view = renderRuntime((value) => {
      runtime = value;
    });

    expect(runtime.connectionState).toBe("needs_setup");
    expect(fetchMock).not.toHaveBeenCalled();

    await act(async () => {
      await runtime.setBackendOrigin(" http://localhost:8000/api/ ");
    });

    expect(window.localStorage.getItem("hermione-backend-origin")).toBe("http://localhost:8000");
    expect(runtime.backendOrigin).toBe("http://localhost:8000");
    expect(runtime.connectionState).toBe("connected");
    await view.unmount();
  });

  it("revalidates a saved origin before exposing the app", async () => {
    window.localStorage.setItem("hermione-backend-origin", "http://localhost:8000");
    const fetchMock = vi.fn().mockResolvedValue(response());
    vi.stubGlobal("fetch", fetchMock);
    let runtime!: BackendRuntimeValue;
    const view = renderRuntime((value) => {
      runtime = value;
    });

    expect(runtime.connectionState).toBe("checking");
    await act(async () => {
      await Promise.resolve();
    });

    expect(runtime.connectionState).toBe("connected");
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/bootstrap",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    await view.unmount();
  });

  it("finishes saved-origin startup and reload after StrictMode effect replay", async () => {
    window.localStorage.setItem("hermione-backend-origin", "http://localhost:8000");
    const pending: ((value: Response) => void)[] = [];
    const fetchMock = vi.fn(() => new Promise<Response>((resolve) => pending.push(resolve)));
    vi.stubGlobal("fetch", fetchMock);
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    let runtime!: BackendRuntimeValue;
    let view = renderRuntime((value) => { runtime = value; }, true);

    // StrictMode cleans up the first effect and starts a live replacement.
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(runtime.connectionState).toBe("checking");
    await act(async () => pending[0](response()));
    expect(runtime.connectionState).toBe("checking");
    await act(async () => pending[1](response()));
    expect(runtime.connectionState).toBe("connected");
    expect(runtime.connectionError).toBeNull();
    expect(runtime.endpointKey).toBe("http://localhost:8000");
    expect(setItem).not.toHaveBeenCalled();
    await view.unmount();

    // A new provider reads the persisted endpoint again, as a reload does.
    view = renderRuntime((value) => { runtime = value; }, true);
    expect(runtime.connectionState).toBe("checking");
    expect(fetchMock).toHaveBeenCalledTimes(4);
    await act(async () => pending[3](response()));
    expect(runtime.connectionState).toBe("connected");
    // A late failure from the retired probe must not replace the live result.
    await act(async () => pending[2](response(503)));
    expect(runtime.connectionState).toBe("connected");
    expect(runtime.connectionError).toBeNull();
    await view.unmount();
  });

  it.each([
    ["unreachable", () => Promise.reject(new TypeError("offline")), "network_error"],
    ["incompatible", () => Promise.resolve(response(200, { ...bootstrap, api_version: "unsupported" })), "incompatible_backend"],
  ])("recovers a saved %s origin under StrictMode", async (state, fail, code) => {
    window.localStorage.setItem("hermione-backend-origin", "http://localhost:8000");
    const fetchMock = vi.fn(fail);
    vi.stubGlobal("fetch", fetchMock);
    let runtime!: BackendRuntimeValue;
    const view = renderRuntime((value) => { runtime = value; }, true);
    await act(async () => { await Promise.resolve(); });

    expect(runtime.connectionState).toBe(state);
    expect(runtime.connectionError).toMatchObject({ code });
    expect(window.localStorage.getItem("hermione-backend-origin")).toBe("http://localhost:8000");

    fetchMock.mockImplementation(() => Promise.resolve(response()));
    await act(async () => { await runtime.retryBackendOrigin(); });
    expect(runtime.connectionState).toBe("connected");
    expect(runtime.connectionError).toBeNull();
    await view.unmount();
  });

  it("keeps the old endpoint active when a replacement probe fails", async () => {
    window.localStorage.setItem("hermione-backend-origin", "http://localhost:8000");
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(response())
      .mockResolvedValueOnce(response(503, { error: { code: "offline", message: "Unavailable" } }));
    vi.stubGlobal("fetch", fetchMock);
    let runtime!: BackendRuntimeValue;
    const view = renderRuntime((value) => {
      runtime = value;
    });
    await act(async () => {
      await Promise.resolve();
    });

    let thrown: unknown;
    await act(async () => {
      try {
        await runtime.setBackendOrigin("http://other-host:8000");
      } catch (error) {
        thrown = error;
      }
    });

    expect(thrown).toMatchObject({ code: "bootstrap_http_error", state: "http_error" });
    expect(runtime.backendOrigin).toBe("http://localhost:8000");
    expect(runtime.connectionState).toBe("connected");
    expect(window.localStorage.getItem("hermione-backend-origin")).toBe("http://localhost:8000");
    await view.unmount();
  });

  it("ignores retired startup results after clearing the saved origin", async () => {
    window.localStorage.setItem("hermione-backend-origin", "http://localhost:8000");
    const pending: ((value: Response) => void)[] = [];
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => pending.push(resolve))));
    let runtime!: BackendRuntimeValue;
    const view = renderRuntime((value) => { runtime = value; }, true);

    act(() => runtime.clearBackendOrigin());
    expect(runtime.connectionState).toBe("needs_setup");
    expect(runtime.endpointKey).toBe("unset");
    await act(async () => {
      pending[0](response());
      pending[1](response(503));
    });
    expect(runtime.connectionState).toBe("needs_setup");
    expect(runtime.connectionError).toBeNull();
    expect(runtime.backendOrigin).toBeNull();
    expect(window.localStorage.getItem("hermione-backend-origin")).toBeNull();
    await view.unmount();
  });

  it("changes the endpoint client/cache key only after a replacement is saved", async () => {
    window.localStorage.setItem("hermione-backend-origin", "http://localhost:8000");
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(response()));
    vi.stubGlobal("fetch", fetchMock);
    let runtime!: BackendRuntimeValue;
    const view = renderRuntime((value) => { runtime = value; }, true);
    await act(async () => { await Promise.resolve(); });
    const oldClient = runtime.dataClient;

    await act(async () => { await runtime.testBackendOrigin("http://other-host:8000"); });
    expect(runtime.endpointKey).toBe("http://localhost:8000");
    expect(window.localStorage.getItem("hermione-backend-origin")).toBe("http://localhost:8000");

    await act(async () => { await runtime.setBackendOrigin("http://other-host:8000/api/"); });
    expect(runtime.connectionState).toBe("connected");
    expect(runtime.endpointKey).toBe("http://other-host:8000");
    expect(runtime.dataClient).not.toBe(oldClient);
    expect(window.localStorage.getItem("hermione-backend-origin")).toBe("http://other-host:8000");
    // Saving an already validated endpoint does not launch another startup probe.
    expect(fetchMock).toHaveBeenCalledTimes(4);
    await view.unmount();
  });

  it("does not activate an endpoint when local storage rejects the write", async () => {
    const fetchMock = vi.fn().mockResolvedValue(response());
    vi.stubGlobal("fetch", fetchMock);
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("storage disabled");
    });
    let runtime!: BackendRuntimeValue;
    const view = renderRuntime((value) => {
      runtime = value;
    });

    let thrown: unknown;
    await act(async () => {
      try {
        await runtime.setBackendOrigin("http://localhost:8000");
      } catch (error) {
        thrown = error;
      }
    });

    expect(setItem).toHaveBeenCalledWith("hermione-backend-origin", "http://localhost:8000");
    expect(thrown).toMatchObject({ code: "storage_error", state: "storage_error" });
    expect(runtime.backendOrigin).toBeNull();
    expect(runtime.connectionState).toBe("storage_error");
    await view.unmount();
  });

  it("keeps mock mode deterministic and never probes or persists an endpoint", async () => {
    vi.stubEnv("VITE_DATA_CLIENT", "mock");
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    let runtime!: BackendRuntimeValue;
    const view = renderRuntime((value) => {
      runtime = value;
    });

    expect(runtime.mode).toBe("mock");
    expect(runtime.connectionState).toBe("connected");
    await expect(runtime.setBackendOrigin("http://localhost:8000")).rejects.toMatchObject({
      code: "invalid_origin",
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(setItem).not.toHaveBeenCalledWith("hermione-backend-origin", expect.any(String));
    await view.unmount();
  });
});
