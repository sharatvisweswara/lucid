import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { ChatThread } from "./ChatThread";

describe("ChatThread", () => {
  it("keeps the compact finalizing state above the completed assistant message", () => {
    const html = renderToStaticMarkup(
      <ChatThread
        messages={[
          {
            id: "user-1",
            role: "user",
            content: "Tell me more",
            status: "ready",
          },
          {
            id: "assistant-1",
            role: "assistant",
            content: "Here is the answer.",
            status: "ready",
            citations: [],
          },
        ]}
        pending={false}
        retainedActivity={{
          messageId: "assistant-1",
          turn: {
            assistantDraft: "Here is the answer.",
            thinking: "Checking the relevant document.",
            toolCalls: [],
            activityCollapsed: true,
            thinkingStarted: true,
            phase: "finalizing",
          },
        }}
        selectedId={null}
        onSelectCitation={vi.fn()}
      />,
    );

    expect(html).toContain("Finalizing answer…");
    expect(html).toContain("Here is the answer.");
  });

  it("shows the live draft placeholder text as thinking", () => {
    const html = renderToStaticMarkup(
      <ChatThread
        messages={[]}
        pending={false}
        streamingTurn={{
          assistantDraft: "",
          thinking: "",
          toolCalls: [],
          activityCollapsed: false,
          thinkingStarted: false,
        }}
        selectedId={null}
        onSelectCitation={vi.fn()}
      />,
    );

    expect(html).toContain("thinking...");
  });

  it("keeps a collapsed thinking strip when no structured activity was streamed", () => {
    const html = renderToStaticMarkup(
      <ChatThread
        messages={[
          {
            id: "assistant-1",
            role: "assistant",
            content: "Direct answer.",
            status: "ready",
            citations: [],
          },
        ]}
        pending={false}
        retainedActivity={{
          messageId: "assistant-1",
          turn: {
            assistantDraft: "Direct answer.",
            thinking: "",
            toolCalls: [],
            activityCollapsed: true,
            thinkingStarted: false,
          },
        }}
        selectedId={null}
        onSelectCitation={vi.fn()}
      />,
    );

    expect(html).toContain("thinking...");
    expect(html).toContain("Direct answer.");
  });

  it("shows cancellation acknowledgement and retryable cancelled messages", () => {
    const html = renderToStaticMarkup(
      <ChatThread
        messages={[
          {
            id: "assistant-cancelled",
            role: "assistant",
            content: "",
            status: "cancelled",
          },
        ]}
        pending={false}
        streamingTurn={null}
        selectedId={null}
        onSelectCitation={vi.fn()}
        onRetryMessage={vi.fn()}
      />,
    );

    expect(html).toContain("This reply was cancelled.");
    expect(html).toContain("Retry");
  });

  it("keeps cancel disabled while acknowledgement is pending", () => {
    const html = renderToStaticMarkup(
      <ChatThread
        messages={[]}
        pending={false}
        streamingTurn={{
          assistantDraft: "Partial answer",
          thinking: "",
          toolCalls: [],
          activityCollapsed: true,
          thinkingStarted: false,
        }}
        selectedId={null}
        onSelectCitation={vi.fn()}
        onCancelTurn={vi.fn()}
        cancelling
      />,
    );

    expect(html).toContain("Cancelling…");
    expect(html).toContain("disabled");
  });
});
