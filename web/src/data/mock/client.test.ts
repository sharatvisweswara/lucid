import { describe, expect, it } from "vitest";
import { createMockDataClient, mockDataClient } from "./client";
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

describe("mockDataClient inbox snooze", () => {
  it("moves an item to Snoozed and protects a replacement schedule from stale undo", async () => {
    const client = createMockDataClient();
    const item = (await client.inbox("all")).items[0]!;
    const firstUntil = new Date(Date.now() + 60 * 60_000).toISOString();
    const replacementUntil = new Date(Date.now() + 2 * 60 * 60_000).toISOString();

    const scheduled = await client.snoozeInboxItem(item.document.id, firstUntil, null);
    expect((await client.inbox("all")).items.map((entry) => entry.document.id)).not.toContain(
      item.document.id,
    );
    expect((await client.inbox("snoozed")).items).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ document: expect.objectContaining({ id: item.document.id }) }),
      ]),
    );

    const replacement = await client.snoozeInboxItem(item.document.id, replacementUntil, scheduled);
    await expect(client.cancelInboxSnooze(item.document.id, scheduled)).rejects.toMatchObject({
      code: "INVALID_INBOX_TRANSITION",
    });
    await client.cancelInboxSnooze(item.document.id, replacement);
    expect((await client.inbox("all")).items.map((entry) => entry.document.id)).toContain(
      item.document.id,
    );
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
      "turn_running",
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

describe("mockDataClient GitHub and Jira stream contracts", () => {
  it("creates connector streams without retaining either access token", async () => {
    const client = createMockDataClient();
    const github = await client.addGithubStream({ owner_repo: "octo-org/repository", token: "github-token" });
    const jira = await client.addJiraStream({
      site_url: "https://team.atlassian.net", project: "HERM", email: "ada@example.com", token: "jira-token", jql: "project = HERM",
    });

    expect(github).toMatchObject({ kind: "github", title: "octo-org/repository", config: { repos: ["octo-org/repository"] } });
    expect(jira).toMatchObject({ kind: "jira", config: { site_url: "https://team.atlassian.net", project: "HERM", email: "ada@example.com", jql: "project = HERM" } });
    expect(JSON.stringify([github, jira])).not.toContain("github-token");
    expect(JSON.stringify([github, jira])).not.toContain("jira-token");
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

describe("mockDataClient entity curation contracts", () => {
  it("canonicalizes aliases and retired source IDs while aggregating document mentions", async () => {
    const client = createMockDataClient();
    const added = await client.addEntityAlias(5, "Obscure Books");
    expect(added.operation).toBe("alias_added");
    expect((await client.getEntities("Books")).flatMap((group) => group.entities)).toEqual(
      expect.arrayContaining([expect.objectContaining({ entity_id: 5 })]),
    );

    const merged = await client.mergeEntities(5, 2, "mock-entity-merge");
    expect(merged).toMatchObject({
      operation: "merge",
      source_entity_id: 5,
      affected_document_count: 1,
      idempotent: false,
    });
    const redirected = await client.getEntity(5);
    expect(redirected.resolved_from_entity_id).toBe(5);
    expect(redirected.documents).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          document_id: DOC_IDS.noSummary,
          mention_count: 4,
        }),
      ]),
    );
    expect((await client.getDocumentEntities(DOC_IDS.noSummary))).toEqual([
      expect.objectContaining({ entity_id: 2, document_count: 4 }),
    ]);
    expect((await client.library({ entity: "5" })).items.map((item) => item.id)).toContain(
      DOC_IDS.noSummary,
    );

    await expect(client.mergeEntities(5, 1)).rejects.toMatchObject({ code: "merge_conflict" });
  });

  it("returns one canonical search row when an alias and retired spelling both match", async () => {
    const client = createMockDataClient();
    await client.addEntityAlias(5, "Obscure Books");
    await client.mergeEntities(5, 2, "deduplicate-search");

    const matches = (await client.getEntities("Obscure")).flatMap((group) => group.entities);

    expect(matches.map((entity) => entity.entity_id)).toEqual([2]);
    expect(new Set(matches.map((entity) => entity.entity_id)).size).toBe(matches.length);
    expect((await client.getEntity(2)).documents).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ document_id: DOC_IDS.noSummary, mention_count: 4 }),
      ]),
    );
  });

  it("preserves replay summaries and rejects incompatible idempotency-key reuse", async () => {
    const client = createMockDataClient();

    await client.mergeEntities(5, 2, "one-merge");
    await expect(client.mergeEntities(5, 2, "one-merge")).resolves.toMatchObject({
      affected_document_count: 1,
      idempotent: true,
    });
    await expect(client.mergeEntities(3, 2, "one-merge")).rejects.toMatchObject({
      code: "idempotency_conflict",
    });
  });

  it("flattens prior redirects and preserves their audit history across chained merges", async () => {
    const client = createMockDataClient();

    await client.mergeEntities(5, 2, "first-merge");
    const secondMerge = await client.mergeEntities(2, 3, "second-merge");

    expect(secondMerge.affected_document_count).toBe(4);
    const oldestRedirect = await client.getEntity(5);
    expect(oldestRedirect).toMatchObject({
      entity: { entity_id: 3 },
      resolved_from_entity_id: 5,
    });
    expect(oldestRedirect.aliases.map((alias) => alias.source_entity_id)).toEqual(
      expect.arrayContaining([2, 5]),
    );
    expect(oldestRedirect.curation_events.map((event) => event.source_entity_id)).toEqual([
      5,
      2,
    ]);
    await expect(client.library({ entity: "5" })).resolves.toMatchObject({
      items: expect.arrayContaining([
        expect.objectContaining({ id: DOC_IDS.noSummary }),
      ]),
    });
  });

  it("keeps mutation state isolated between separately created clients", async () => {
    const first = createMockDataClient();
    const second = createMockDataClient();

    await first.addEntityAlias(5, "Straße");
    await expect(second.getEntities("STRASSE")).resolves.toEqual([]);
    expect((await first.getEntities("STRASSE")).flatMap((group) => group.entities)).toEqual([
      expect.objectContaining({ entity_id: 5 }),
    ]);
  });

  it("matches backend type normalization and deterministic result ordering", async () => {
    const client = createMockDataClient();

    const groups = await client.getEntities("", "TECHNOLOGY", 2);
    expect(groups).toHaveLength(1);
    expect(groups[0]?.entities.map((entity) => entity.entity_id)).toEqual([2, 3]);
    expect(groups[0]?.total_count).toBe(3);
  });

  it("uses the same stable lowercase policy errors as the HTTP API", async () => {
    const client = createMockDataClient();

    await expect(client.addEntityAlias(999999, "Missing")).rejects.toMatchObject({
      code: "entity_not_found",
    });
    await expect(client.removeEntityAlias(5, 999999)).rejects.toMatchObject({
      code: "alias_not_found",
    });
    await expect(client.mergeEntities(5, 1)).rejects.toMatchObject({ code: "type_mismatch" });
  });
});
