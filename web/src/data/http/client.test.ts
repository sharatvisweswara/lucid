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

describe("HTTP entity curation contract", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("uses the dedicated alias and idempotent merge endpoints", async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(new Response(
        JSON.stringify({
          operation: "merge",
          entity: { entity_id: 2, name: "OpenAI", entity_type: "organization", description: null, document_count: 1 },
          alias: null,
          source_entity_id: 1,
          affected_document_count: 1,
          idempotent: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      )),
    );
    vi.stubGlobal("fetch", fetchMock);
    const client = createHttpDataClient("http://localhost:8000/");

    await client.addEntityAlias(2, "Open AI");
    await client.removeEntityAlias(2, 7);
    await client.mergeEntities(1, 2, "merge-request-1");
    await client.mergeEntities(1, 2, "");
    await client.mergeEntities(1, 2);
    await client.getEntities("Open", "organization", 7);

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "http://localhost:8000/api/entities/2/aliases",
      expect.objectContaining({ method: "POST", body: '{"name":"Open AI"}' }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8000/api/entities/2/aliases/7",
      expect.objectContaining({ method: "DELETE" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "http://localhost:8000/api/entities/1/merge",
      expect.objectContaining({
        method: "POST",
        body: '{"target_entity_id":2}',
        headers: expect.objectContaining({
          "Content-Type": "application/json",
          "Idempotency-Key": "merge-request-1",
        }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      4,
      "http://localhost:8000/api/entities/1/merge",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({ "Idempotency-Key": "" }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      5,
      "http://localhost:8000/api/entities/1/merge",
      expect.objectContaining({
        method: "POST",
        headers: expect.not.objectContaining({ "Idempotency-Key": expect.anything() }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      6,
      "http://localhost:8000/api/entities?query=Open&type=organization&limit=7",
      expect.any(Object),
    );
  });
});
