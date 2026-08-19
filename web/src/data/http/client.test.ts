import { afterEach, describe, expect, it, vi } from "vitest";
import { createHttpDataClient } from "./client";
import type { ChatStreamEvent } from "../types";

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

describe("HTTP chat streaming fallback", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("uses the synchronous conversation route when SSE is rejected before it starts", async () => {
    const conversation = {
      id: "chat-1",
      title: "Question",
      preview: "Answer",
      status: "ready",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:01Z",
      messages: [
        { id: "user-1", role: "user", content: "Question", status: "ready" },
        { id: "assistant-1", role: "assistant", content: "Answer", status: "ready", citations: [] },
      ],
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("SSE unavailable", { status: 404 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify(conversation), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    const events: ChatStreamEvent[] = [];

    await createHttpDataClient("http://localhost:8000").streamChatMessage(null, "Question", (event) => {
      events.push(event);
    });

    expect(events.map((event) => event.event)).toEqual([
      "message_started",
      "phase",
      "message_completed",
    ]);
    expect(events[1]).toEqual({ event: "phase", data: { phase: "finalizing" } });
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8000/api/intelligence/chat/conversations",
      expect.objectContaining({ method: "POST", body: '{"message":"Question"}' }),
    );
  });
});
