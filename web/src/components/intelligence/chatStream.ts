import type { ChatPhase, ChatStreamEvent } from "@/data/types";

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
  phase?: ChatPhase;
}

export function createLiveChatTurn(): LiveChatTurn {
  return {
    assistantDraft: "",
    thinking: "",
    toolCalls: [],
    activityCollapsed: false,
    thinkingStarted: false,
    phase: "planning",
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
    case "phase":
      return { ...state, phase: event.data.phase };
    case "thinking_started":
      return { ...state, thinkingStarted: true };
    case "thinking_delta":
      // Reasoning text is intentionally not user-visible. The compact phase
      // state explains progress without surfacing provider chain-of-thought.
      return state;
    case "tool_call_started":
      return {
        ...state,
        phase: "calling_tool",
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
  return Boolean(state?.phase || state?.thinkingStarted || state?.toolCalls.length);
}

export function summarizeLiveActivity(state: LiveChatTurn): string {
  switch (state.phase) {
    case "calling_tool":
      return "Calling tool…";
    case "finalizing":
      return "Finalizing answer…";
    case "planning":
    default:
      return "Planning answer…";
  }
}
