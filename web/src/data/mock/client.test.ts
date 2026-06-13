import { describe, expect, it } from "vitest";
import { mockDataClient } from "./client";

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
