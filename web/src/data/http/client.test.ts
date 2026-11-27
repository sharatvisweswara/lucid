import { afterEach, describe, expect, it, vi } from "vitest";
import { createHttpDataClient } from "./client";

function durableChatPayload(status = "queued") {
  const now = "2026-08-19T00:00:00Z";
  const turn = {
    id: "turn-1",
    conversation_id: "conversation-1",
    user_message_id: "user-1",
    assistant_message_id: "assistant-1",
    status,
    attempt: 0,
    event_sequence: 1,
    phase: status === "queued" ? "queued" : "completed",
    assistant_draft: status === "succeeded" ? "Durable answer" : "",
    error_code: null,
    error: null,
    deadline_at: now,
    created_at: now,
    started_at: null,
    finished_at: status === "succeeded" ? now : null,
    updated_at: now,
  };
  const userMessage = { id: "user-1", role: "user", content: "Question", status: "ready" };
  const assistantMessage = {
    id: "assistant-1",
    role: "assistant",
    content: status === "succeeded" ? "Durable answer" : "",
    status: status === "succeeded" ? "ready" : "pending",
  };
  const conversation = {
    id: "conversation-1",
    title: "Question",
    preview: assistantMessage.content,
    status: status === "succeeded" ? "ready" : "processing",
    created_at: now,
    updated_at: now,
    messages: [userMessage, assistantMessage],
    active_turn: status === "queued" ? turn : null,
  };
  return {
    turn,
    conversation,
    user_message: userMessage,
    assistant_message: assistantMessage,
  };
}

describe("HTTP durable chat contract", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("submits with idempotency and follows persisted events from the accepted cursor", async () => {
    const accepted = durableChatPayload();
    const completed = durableChatPayload("succeeded");
    completed.turn.event_sequence = 2;
    const streamBody = `id: 2\nevent: message_completed\ndata: ${JSON.stringify(completed)}\n\n`;
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify(accepted), {
          status: 202,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(streamBody, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    const events: Array<{ event: string; sequence?: number }> = [];

    await createHttpDataClient("http://localhost:8000").streamChatMessage(
      null,
      "Question",
      (event) => events.push(event),
    );

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "http://localhost:8000/api/intelligence/chat/turns",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({ "Idempotency-Key": expect.any(String) }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8000/api/intelligence/chat/turns/turn-1/events?after=1",
      expect.objectContaining({
        headers: expect.objectContaining({ "Last-Event-ID": "1" }),
      }),
    );
    expect(events.map((event) => event.event)).toEqual([
      "message_started",
      "message_completed",
    ]);
    expect(events[1]?.sequence).toBe(2);
  });

  it("reuses the same idempotency key after a transient submission disconnect", async () => {
    const accepted = durableChatPayload();
    const completed = durableChatPayload("succeeded");
    completed.turn.event_sequence = 2;
    const streamBody = `id: 2\nevent: message_completed\ndata: ${JSON.stringify(completed)}\n\n`;
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("connection reset"))
      .mockResolvedValueOnce(
        new Response(JSON.stringify(accepted), {
          status: 202,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(new Response(streamBody, { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await createHttpDataClient("http://localhost:8000").streamChatMessage(
      null,
      "Question",
      vi.fn(),
    );

    const firstHeaders = fetchMock.mock.calls[0]?.[1]?.headers as Record<string, string>;
    const retryHeaders = fetchMock.mock.calls[1]?.[1]?.headers as Record<string, string>;
    expect(firstHeaders["Idempotency-Key"]).toBe(retryHeaders["Idempotency-Key"]);
  });
});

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

describe("HTTP GitHub and Jira stream contracts", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("posts each connector setup request to its dedicated endpoint", async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify({ id: "stream-1", kind: "github" }), {
        status: 200, headers: { "Content-Type": "application/json" },
      })),
    );
    vi.stubGlobal("fetch", fetchMock);
    const client = createHttpDataClient("http://localhost:8000");

    await client.addGithubStream({ owner_repo: "octo-org/repository", token: "github-token" });
    await client.addJiraStream({
      site_url: "https://team.atlassian.net", project: "HERM", email: "ada@example.com", token: "jira-token", jql: "project = HERM",
    });

    expect(fetchMock).toHaveBeenNthCalledWith(
      1, "http://localhost:8000/api/streams/github",
      expect.objectContaining({ method: "POST", body: '{"owner_repo":"octo-org/repository","token":"github-token"}' }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2, "http://localhost:8000/api/streams/jira",
      expect.objectContaining({ method: "POST", body: '{"site_url":"https://team.atlassian.net","project":"HERM","email":"ada@example.com","token":"jira-token","jql":"project = HERM"}' }),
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

describe("HTTP durable chat failures", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("does not create a duplicate through a synchronous fallback when submission fails", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(JSON.stringify({ error: { code: "NOT_FOUND", message: "Unavailable" } }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      createHttpDataClient("http://localhost:8000").streamChatMessage(
        null,
        "Question",
        vi.fn(),
      ),
    ).rejects.toMatchObject({ code: "NOT_FOUND", message: "Unavailable" });

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("HTTP activity contract", () => {
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });
  it("passes bounded feed filters and opaque cursor as query parameters with cancellation", async () => {
    const payload = { items: [], active: [], next_cursor: null, worker_status: "online", observed_at: "2026-11-15T00:00:00Z", history_started_at: null };
    const request = vi.fn().mockResolvedValue(new Response(JSON.stringify(payload), { status: 200 }));
    vi.stubGlobal("fetch", request);
    const controller = new AbortController();
    expect(await createHttpDataClient("http://localhost:8000").getActivity({ category: "sync", status: "failed", before: "id+opaque/=", limit: 25, run_id: "job:123" }, controller.signal)).toEqual(payload);
    const [url, options] = request.mock.calls[0]!;
    const parsed = new URL(url);
    expect(parsed.pathname).toBe("/api/activity");
    expect(Object.fromEntries(parsed.searchParams)).toEqual({ category: "sync", status: "failed", before: "id+opaque/=", limit: "25", run_id: "job:123" });
    expect(options.signal.aborted).toBe(false);
    controller.abort();
    expect(options.signal.aborted).toBe(true);
  });
  it("settles a stalled activity request at its deadline instead of showing live status indefinitely", async () => {
    const deadline = new AbortController();
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(deadline.signal);
    vi.stubGlobal("fetch", vi.fn((_url, options: RequestInit) => new Promise((_resolve, reject) => {
      options.signal!.addEventListener("abort", () => reject(new DOMException("Timed out", "TimeoutError")), { once: true });
    })));
    const request = createHttpDataClient("http://localhost:8000").getActivity();
    const settled = expect(request).rejects.toMatchObject({ code: "network_error" });
    deadline.abort();
    await settled;
    expect(timeout).toHaveBeenCalledWith(5_000);
  });

});


describe("Plaid browser handoff", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each([
    "https://another.test/api/streams/plaid/browser/enroll#fixture",
    "/api/streams/plaid/browser/enroll?redirect=other#fixture",
    "/api/streams/plaid/browser/enroll",
    "/somewhere-else#fixture",
    "http://:bad@localhost:8000/api/streams/plaid/browser/enroll#fixture",
  ])("rejects unsafe handoff %s", async (url) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ url, id: "fixture", expires_in_seconds: 300 })));
    await expect(createHttpDataClient("http://localhost:8000").startPlaidSetup({})).rejects.toThrow("link is invalid");
  });

  it("resolves the relative fragment against the configured backend origin", async () => {
    const url = "/api/streams/plaid/browser/enroll#test-capability";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ url, id: "fixture", expires_in_seconds: 300 })));
    const handoff = await createHttpDataClient("http://localhost:8000").startPlaidSetup({});
    expect(handoff.url).toBe(`http://localhost:8000${url}`);
  });
});
