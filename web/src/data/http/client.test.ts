import { afterEach, describe, expect, it, vi } from "vitest";
import { createHttpDataClient } from "./client";

describe("HTTP email capture contract", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends setup policy and dedicated capture edits through their narrow endpoints", async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(new Response(
        JSON.stringify({ id: "email-1", kind: "email", capture_status: { strategy: "starred" } }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      )),
    );
    vi.stubGlobal("fetch", fetchMock);
    const client = createHttpDataClient("http://localhost:8000/");

    await client.addEmailStream({
      host: "imap.example.com",
      username: "ada@example.com",
      password: "secret",
      email_capture: { strategy: "starred", initial_backfill_count: 20 },
    });
    await client.updateEmailCapture("email-1", { strategy: "all" });

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "http://localhost:8000/api/streams/email",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"email_capture"'),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8000/api/streams/email-1/email-capture",
      expect.objectContaining({ method: "PATCH", body: '{"strategy":"all"}' }),
    );
  });
});
