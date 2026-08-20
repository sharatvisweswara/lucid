import { describe, expect, it } from "vitest";
import { applyChatStreamEvent, createLiveChatTurn } from "./chatStream";

describe("chatStream", () => {
  it("surfaces compact lifecycle phases without retaining reasoning text", () => {
    let state = createLiveChatTurn();

    state = applyChatStreamEvent(state, { event: "phase", data: { phase: "planning" } });
    expect(state.phase).toBe("planning");

    state = applyChatStreamEvent(state, {
      event: "thinking_delta",
      data: { content: "Private chain of thought" },
    });
    expect(state.thinking).toBe("");

    state = applyChatStreamEvent(state, { event: "phase", data: { phase: "finalizing" } });
    expect(state.phase).toBe("finalizing");
  });

  it("collapses activity once assistant text begins streaming", () => {
    let state = createLiveChatTurn();

    state = applyChatStreamEvent(state, {
      event: "thinking_started",
      data: {},
    });
    state = applyChatStreamEvent(state, {
      event: "thinking_delta",
      data: { content: "Checking evidence.\n" },
    });
    state = applyChatStreamEvent(state, {
      event: "tool_call_started",
      data: {
        tool_name: "retrieve_context",
        arguments: { query: "RRF" },
      },
    });

    expect(state.activityCollapsed).toBe(false);
    expect(state.toolCalls[0]?.status).toBe("running");

    state = applyChatStreamEvent(state, {
      event: "assistant_delta",
      data: { content: "RRF combines rankings." },
    });

    expect(state.assistantDraft).toBe("RRF combines rankings.");
    expect(state.activityCollapsed).toBe(true);
  });

  it("marks the most recent matching tool call complete", () => {
    let state = createLiveChatTurn();

    state = applyChatStreamEvent(state, {
      event: "tool_call_started",
      data: {
        tool_name: "retrieve_context",
        arguments: { query: "RRF", limit: 8 },
      },
    });
    state = applyChatStreamEvent(state, {
      event: "tool_call_completed",
      data: {
        tool_name: "retrieve_context",
        arguments: { query: "RRF", limit: 8 },
        returned_document_ids: ["doc-1", "doc-2"],
      },
    });

    expect(state.toolCalls[0]).toEqual({
      tool_name: "retrieve_context",
      arguments: { query: "RRF", limit: 8 },
      returned_document_ids: ["doc-1", "doc-2"],
      status: "completed",
    });
  });

  it("replaces a partial draft with a durable snapshot after reconnect", () => {
    const state = { ...createLiveChatTurn(), assistantDraft: "stale partial" };
    const next = applyChatStreamEvent(state, {
      event: "assistant_snapshot",
      sequence: 7,
      data: { content: "authoritative persisted draft" },
    });

    expect(next.assistantDraft).toBe("authoritative persisted draft");
  });
});
