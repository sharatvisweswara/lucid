// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from "vitest";
import {
  BackendConnectionError,
  SUPPORTED_API_VERSIONS,
  probeBackendOrigin,
  validateBackendOrigin,
  validateBootstrap,
} from "./runtime-context";

const validBootstrap = {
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

function expectToThrowMatching(fn: () => unknown, expected: Record<string, unknown>) {
  try {
    fn();
    throw new Error("Expected function to throw.");
  } catch (error) {
    expect(error).toMatchObject(expected);
  }
}

describe("backend origin contract", () => {
  it.each([
    [" http://127.0.0.1:8000/ ", "http://127.0.0.1:8000"],
    ["http://127.0.0.1:8000/api", "http://127.0.0.1:8000"],
    ["https://example.test/api/", "https://example.test"],
  ])("canonicalizes %s", (input, expected) => {
    expect(validateBackendOrigin(input)).toBe(expected);
  });

  it.each([
    "",
    "localhost:8000",
    "ftp://localhost:8000",
    "http://user:pass@localhost:8000",
    "http://localhost:8000/api/bootstrap",
    "http://localhost:8000?debug=1",
    "http://localhost:8000#fragment",
  ])("rejects invalid origin %s", (input) => {
    expectToThrowMatching(() => validateBackendOrigin(input), {
      code: "invalid_origin",
      state: "invalid_input",
    });
  });
});

describe("bootstrap contract", () => {
  it("accepts the current exact handshake", () => {
    expect(validateBootstrap(validBootstrap)).toEqual(validBootstrap);
    expect(SUPPORTED_API_VERSIONS).toEqual(["2026-06-16"]);
  });

  it.each([
    ["wrong product", { ...validBootstrap, product_name: "Other Service" }],
    ["unknown API version", { ...validBootstrap, api_version: "2027-01-01" }],
    ["missing capability", { ...validBootstrap, capabilities: { triage: true } }],
    ["invalid stream kinds", { ...validBootstrap, supported_stream_kinds: ["rss", 4] }],
  ])("rejects %s", (_label, payload) => {
    expectToThrowMatching(() => validateBootstrap(payload), {
      code: "incompatible_backend",
      state: "incompatible",
    });
  });
});

describe("bootstrap probing", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("requests the normalized API path and validates the response", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(validBootstrap), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(probeBackendOrigin("http://localhost:8000/api/")).resolves.toEqual(validBootstrap);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/bootstrap",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });

  it("keeps an HTML non-2xx response in the HTTP error state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("<html>not Hermione</html>", { status: 404 })),
    );

    await expect(probeBackendOrigin("http://localhost:8000")).rejects.toMatchObject({
      code: "bootstrap_http_error",
      state: "http_error",
    });
  });

  it("keeps a malformed 2xx response in the incompatible state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ product_name: "Other Service" }), { status: 200 }),
      ),
    );

    await expect(probeBackendOrigin("http://localhost:8000")).rejects.toMatchObject({
      code: "incompatible_backend",
      state: "incompatible",
    });
  });

  it("classifies a non-JSON 2xx response as incompatible", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("not JSON", { status: 200 })));

    await expect(probeBackendOrigin("http://localhost:8000")).rejects.toMatchObject({
      code: "incompatible_backend",
      state: "incompatible",
    });
  });

  it("maps transport failures to unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));

    await expect(probeBackendOrigin("http://localhost:8000")).rejects.toMatchObject({
      code: "network_error",
      state: "unreachable",
    } satisfies Partial<BackendConnectionError>);
  });
});
