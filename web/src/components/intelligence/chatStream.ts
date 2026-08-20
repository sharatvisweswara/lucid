import type { ChatStreamEvent } from "@/data/types";

export interface LiveChatToolCall {
  tool_name: string | null;
  arguments: Record<string, unknown> | null;
  returned_document_ids: string[];
  status: "running" | "completed" | "failed";
}

export interface LiveChatTurn {
  assistantDraft: string;
  thinking: string;
  toolCalls: LiveChatToolCall[];
  activityCollapsed: boolean;
  thinkingStarted: boolean;
}

export function createLiveChatTurn(): LiveChatTurn {
  return {
    assistantDraft: "",
    thinking: "",
    toolCalls: [],
    activityCollapsed: false,
    thinkingStarted: false,
  };
}

function matchToolCall(
  toolCall: LiveChatToolCall,
  toolName: string | null,
  args: Record<string, unknown> | null,
): boolean {
  return (
    toolCall.tool_name === toolName &&
    JSON.stringify(toolCall.arguments ?? null) === JSON.stringify(args ?? null)
  );
}

export function applyChatStreamEvent(
  state: LiveChatTurn,
  event: ChatStreamEvent,
): LiveChatTurn {
  switch (event.event) {
    case "thinking_started":
      return { ...state, thinkingStarted: true };
    case "thinking_delta":
      return { ...state, thinking: state.thinking + event.data.content };
    case "tool_call_started":
      return {
        ...state,
        toolCalls: [
          ...state.toolCalls,
          {
            tool_name: event.data.tool_name,
            arguments: event.data.arguments,
            returned_document_ids: [],
            status: "running",
          },
        ],
      };
    case "tool_call_completed":
    case "tool_call_failed": {
      const nextToolCalls = [...state.toolCalls];
      const index = [...nextToolCalls]
        .reverse()
        .findIndex(
          (toolCall) =>
            toolCall.status === "running" &&
            matchToolCall(toolCall, event.data.tool_name, event.data.arguments),
        );
      const targetIndex = index === -1 ? -1 : nextToolCalls.length - 1 - index;
      const status = event.event === "tool_call_completed" ? "completed" : "failed";

      if (targetIndex === -1) {
        nextToolCalls.push({
          tool_name: event.data.tool_name,
          arguments: event.data.arguments,
          returned_document_ids:
            event.event === "tool_call_completed" ? event.data.returned_document_ids : [],
          status,
        });
      } else {
        nextToolCalls[targetIndex] = {
          ...nextToolCalls[targetIndex]!,
          returned_document_ids:
            event.event === "tool_call_completed" ? event.data.returned_document_ids : [],
          status,
        };
      }
      return { ...state, toolCalls: nextToolCalls };
    }
    case "assistant_delta": {
      const assistantDraft = state.assistantDraft + event.data.content;
      return {
        ...state,
        assistantDraft,
        activityCollapsed: assistantDraft.trim().length > 0 ? true : state.activityCollapsed,
      };
    }
    case "assistant_snapshot": {
      const assistantDraft = event.data.content;
      return {
        ...state,
        assistantDraft,
        activityCollapsed: assistantDraft.trim().length > 0 ? true : state.activityCollapsed,
      };
    }
    default:
      return state;
  }
}

export function hasLiveActivity(state: LiveChatTurn | null): boolean {
  return Boolean(
    state &&
      (state.thinkingStarted ||
        state.thinking.trim().length > 0 ||
        state.toolCalls.length > 0),
  );
}

export function summarizeLiveActivity(state: LiveChatTurn): string {
  const completedTools = state.toolCalls.filter((toolCall) => toolCall.status === "completed").length;
  const runningTools = state.toolCalls.filter((toolCall) => toolCall.status === "running").length;
  const parts: string[] = [];

  if (state.thinking.trim()) parts.push("Thought through the answer");
  if (completedTools > 0) parts.push(`used ${completedTools} tool${completedTools === 1 ? "" : "s"}`);
  if (runningTools > 0) parts.push(`running ${runningTools} tool${runningTools === 1 ? "" : "s"}`);

  return parts.join(" · ") || "Working through the answer";
}
