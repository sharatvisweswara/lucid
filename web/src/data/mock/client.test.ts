import { describe, expect, it } from "vitest";
import { mockDataClient } from "./client";
import { DOC_IDS, STREAM_IDS } from "./fixtures";

describe("mockDataClient quarantine reject undo", () => {
  it("restores a rejected item when unreject is called afterwards (undo)", async () => {
    const before = await mockDataClient.listQuarantine();
    const first = before.items[0]!;
    expect(first).toBeTruthy();

    await mockDataClient.rejectQuarantined(first.ledger_id, "spam");

    const afterReject = await mockDataClient.listQuarantine();
    expect(afterReject.items.find((q) => q.ledger_id === first.ledger_id)).toBeUndefined();

    await mockDataClient.unrejectQuarantined(first.ledger_id);

    const afterUndo = await mockDataClient.listQuarantine();
    expect(afterUndo.items.find((q) => q.ledger_id === first.ledger_id)).toBeTruthy();
  });

  it("admit removes a quarantined item without restoring rejected ones", async () => {
    const before = await mockDataClient.listQuarantine();
    const target = before.items[0]!;
    expect(target).toBeTruthy();

    await mockDataClient.admitQuarantined(target.ledger_id);

    const after = await mockDataClient.listQuarantine();
    expect(after.items.find((q) => q.ledger_id === target.ledger_id)).toBeUndefined();
  });
});

describe("mockDataClient inbox batch archive", () => {
  it("returns the classifier score and matched rule for triaged inbox items", async () => {
    const inbox = await mockDataClient.inbox("all");
    const item = inbox.items.find((entry) => entry.document.id === DOC_IDS.rssArticle);

    expect(item).toMatchObject({
      classifier_score: 0.72,
      decided_by_rule: "classifier",
    });
  });

  it("archives and restores a normalized batch, returning its affected ids", async () => {
    const active = await mockDataClient.inbox("all");
    const ids = active.items.slice(0, 1).map((item) => item.document.id);

    const archivedIds = await mockDataClient.archiveInboxItems([ids[0]!, ids[0]!]);
    expect(archivedIds).toEqual(ids);
    expect((await mockDataClient.inbox("all")).items.map((item) => item.document.id)).not.toEqual(
      expect.arrayContaining(ids),
    );

    expect(await mockDataClient.unarchiveInboxItems(ids)).toEqual(ids);
  });

  it("leaves the entire batch unchanged when one item cannot transition", async () => {
    const active = await mockDataClient.inbox("all");
    const id = active.items[0]!.document.id;

    await expect(mockDataClient.archiveInboxItems([id, "not-a-document"])).rejects.toMatchObject({
      code: "INVALID_INBOX_TRANSITION",
    });
    expect((await mockDataClient.inbox("all")).items.map((item) => item.document.id)).toContain(id);
  });

  it("matches the API by allowing an inbox-stream document without a completed triage disposition", async () => {
    await mockDataClient.updateStream(STREAM_IDS.workEmail, { mode: "inbox" });
    try {
      await expect(mockDataClient.archiveInboxItems([DOC_IDS.quarantineSpam])).resolves.toEqual([
        DOC_IDS.quarantineSpam,
      ]);
      await expect(mockDataClient.unarchiveInboxItems([DOC_IDS.quarantineSpam])).resolves.toEqual([
        DOC_IDS.quarantineSpam,
      ]);
    } finally {
      await mockDataClient.updateStream(STREAM_IDS.workEmail, { mode: "capture" });
    }
  });
});

describe("mockDataClient chat conversations", () => {
  it("persists a created conversation and exposes it in recent intelligence", async () => {
    const conversation = await mockDataClient.createChatConversation("What do I know about RRF?");
    const loaded = await mockDataClient.getChatConversation(conversation.id);
    const recents = await mockDataClient.getRecentIntelligence();

    expect(loaded.messages).toHaveLength(2);
    expect(recents.some((item) => item.mode === "chat" && item.id === conversation.id)).toBe(true);
  });

  it("appends follow-up messages to an existing conversation", async () => {
    const conversation = await mockDataClient.createChatConversation("Start here");
    const result = await mockDataClient.sendChatMessage(conversation.id, "Follow up");

    expect(result.conversation.messages).toHaveLength(4);
    expect(result.assistant_message.role).toBe("assistant");
  });

  it("streams chat events before committing the final assistant message", async () => {
    const events: string[] = [];

    await mockDataClient.streamChatMessage(null, "Stream this", (event) => {
      events.push(event.event);
    });

    expect(events).toEqual([
      "message_started",
      "thinking_started",
      "thinking_delta",
      "tool_call_started",
      "tool_call_completed",
      "assistant_delta",
      "assistant_delta",
      "assistant_delta",
      "message_completed",
    ]);
  });
});

describe("mockDataClient scoped intelligence sessions", () => {
  it("carries scope and does not reuse the same query from another scope", async () => {
    const unscoped = await mockDataClient.createSession("search", "Scoped query");
    const scoped = await mockDataClient.createSession("search", "Scoped query", {
      entity: "4",
      from: "2026-01-01T00:00:00Z",
      to: "2026-01-31T23:59:59Z",
    });

    expect(scoped.id).not.toBe(unscoped.id);
    expect(scoped.scope).toEqual({
      entity: "4",
      from: "2026-01-01T00:00:00Z",
      to: "2026-01-31T23:59:59Z",
    });
  });
});

describe("mockDataClient email capture contracts", () => {
  it("defaults new email streams to starred and updates capture mode without retaining a password", async () => {
    const existingEmail = (await mockDataClient.getStreams()).find(
      (item) => item.id === STREAM_IDS.workEmail,
    );
    expect(existingEmail?.capture_status?.strategy).toBe("starred");

    const stream = await mockDataClient.addEmailStream({
      host: "imap.example.com",
      username: "ada@example.com",
      password: "do-not-store",
      mailboxes: "INBOX, Knowledge",
    });

    expect(stream.capture_status?.strategy).toBe("starred");
    expect(stream.config).toMatchObject({
      mailboxes: ["INBOX", "Knowledge"],
      email_capture: { strategy: "starred", initial_backfill_count: 20 },
    });
    expect(JSON.stringify(stream)).not.toContain("do-not-store");

    const updated = await mockDataClient.updateEmailCapture(stream.id, { strategy: "all" });
    expect(updated.capture_status).toMatchObject({
      strategy: "all",
      label: "Capture all mail",
    });
    expect(JSON.stringify(updated)).not.toContain("do-not-store");
  });
});

describe("mockDataClient library sorting", () => {
  it("uses the same source and date sorting contract as the HTTP client", async () => {
    const sourceAscending = await mockDataClient.library({ sort: "source", order: "asc" });
    const createdAscending = await mockDataClient.library({ sort: "created_at", order: "asc" });

    expect(sourceAscending.items.map((document) => document.source_name)).toEqual(
      [...sourceAscending.items.map((document) => document.source_name)].sort(),
    );
    expect(createdAscending.items.map((document) => document.created_at)).toEqual(
      [...createdAscending.items.map((document) => document.created_at)].sort(),
    );
  });
});
