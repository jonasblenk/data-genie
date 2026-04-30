import { mapChatLlmDebugRecord, type ChatLlmDebugRecord, type ChatToolCallRecord } from "@/lib/api";

import type { ChatRenderMessage } from "./chat-message-types";

export function createOptimisticMessages(submissionId: number, nextMessage: string) {
  const optimisticUserMessage: ChatRenderMessage = {
    id: `local-user-${submissionId}`,
    role: "user",
    content: nextMessage,
    citations: [],
    toolCalls: [],
    llmDebug: undefined,
    generationProvider: null,
    generationModel: null,
    generationUsage: null,
    responseDurationSeconds: null,
    createdAt: new Date().toISOString(),
    transient: true,
  };

  const optimisticAssistantMessage: ChatRenderMessage = {
    id: `local-assistant-${submissionId}`,
    role: "assistant",
    content: "",
    citations: [],
    toolCalls: [],
    llmDebug: undefined,
    generationProvider: null,
    generationModel: null,
    generationUsage: null,
    responseDurationSeconds: null,
    createdAt: new Date().toISOString(),
    transient: true,
    waiting: true,
  };

  return {
    optimisticUserMessage,
    optimisticAssistantMessage,
  };
}

function getToolCallStableId(toolCall: ChatToolCallRecord) {
  return (
    toolCall.id ??
    `${toolCall.phase ?? "tool"}:${toolCall.toolName}:${toolCall.documentId ?? toolCall.title ?? toolCall.pluginId ?? toolCall.connectorType}`
  );
}

export function upsertToolCall(
  currentToolCalls: ChatToolCallRecord[],
  nextToolCall: ChatToolCallRecord,
) {
  const stableId = getToolCallStableId(nextToolCall);
  const nextIndex = currentToolCalls.findIndex((entry) => getToolCallStableId(entry) === stableId);

  if (nextIndex >= 0) {
    return currentToolCalls.map((entry, index) => (index === nextIndex ? nextToolCall : entry));
  }

  return [...currentToolCalls, nextToolCall];
}

function mapSearchResults(payload: unknown) {
  if (!Array.isArray(payload)) {
    return undefined;
  }

  return payload
    .filter((entry): entry is Record<string, unknown> => Boolean(entry) && typeof entry === "object")
    .map((entry) => ({
      documentId: typeof entry.document_id === "string" ? entry.document_id : undefined,
      title: String(entry.title ?? ""),
      sourceUrl: typeof entry.source_url === "string" ? entry.source_url : undefined,
      score: typeof entry.score === "number" ? entry.score : undefined,
    }))
    .filter((entry) => entry.title.length > 0);
}

export function mapStreamToolCallRecord(payload: Record<string, unknown>): ChatToolCallRecord {
  return {
    id: typeof payload.id === "string" ? payload.id : undefined,
    phase: typeof payload.phase === "string" ? payload.phase : undefined,
    toolName: String(payload.tool_name ?? ""),
    connectorType: String(payload.connector_type ?? ""),
    toolKind: typeof payload.tool_kind === "string" ? payload.tool_kind : undefined,
    pluginId: typeof payload.plugin_id === "string" ? payload.plugin_id : undefined,
    pluginLabel: typeof payload.plugin_label === "string" ? payload.plugin_label : undefined,
    llmInitiated: Boolean(payload.llm_initiated),
    arguments:
      payload.arguments && typeof payload.arguments === "object"
        ? (payload.arguments as Record<string, unknown>)
        : {},
    result:
      payload.result && typeof payload.result === "object"
        ? (payload.result as Record<string, unknown>)
        : undefined,
    resultSummary:
      typeof payload.result_summary === "string" ? payload.result_summary : undefined,
    approvalId: typeof payload.approval_id === "string" ? payload.approval_id : undefined,
    approvalStatus: typeof payload.approval_status === "string" ? payload.approval_status : undefined,
    searchResults: mapSearchResults(payload.search_results),
    documentId: typeof payload.document_id === "string" ? payload.document_id : undefined,
    title: typeof payload.title === "string" ? payload.title : undefined,
    sourceUrl: typeof payload.source_url === "string" ? payload.source_url : undefined,
    status: String(payload.status ?? "started"),
    startedAt: typeof payload.started_at === "string" ? payload.started_at : undefined,
    completedAt: typeof payload.completed_at === "string" ? payload.completed_at : undefined,
    error: typeof payload.error === "string" ? payload.error : undefined,
  };
}

export function mapCompletedToolCalls(payload: unknown, fallback: ChatToolCallRecord[]) {
  if (!Array.isArray(payload)) {
    return fallback;
  }

  return payload
    .filter((entry): entry is Record<string, unknown> => Boolean(entry) && typeof entry === "object")
    .map((entry) => ({
      ...mapStreamToolCallRecord(entry),
      status: String(entry.status ?? "completed"),
    }));
}

export function readStreamCompletionState({
  payload,
  streamedAnswer,
  streamedCitations,
  streamedGenerationModel,
  streamedGenerationProvider,
  streamedGenerationUsage,
  streamedLlmDebug,
  streamedResponseDuration,
  streamedToolCalls,
}: {
  payload: Record<string, unknown>;
  streamedAnswer: string;
  streamedCitations: ChatRenderMessage["citations"];
  streamedGenerationModel: string | null;
  streamedGenerationProvider: string | null;
  streamedGenerationUsage: { total_tokens?: number } | null;
  streamedLlmDebug: ChatLlmDebugRecord | undefined;
  streamedResponseDuration: number | null;
  streamedToolCalls: ChatToolCallRecord[];
}) {
  return {
    streamedAnswer:
      typeof payload.answer === "string" ? payload.answer : streamedAnswer,
    streamedCitations: Array.isArray(payload.citations)
      ? (payload.citations as typeof streamedCitations)
      : streamedCitations,
    streamedToolCalls: mapCompletedToolCalls(payload.tool_calls, streamedToolCalls),
    streamedGenerationProvider:
      typeof payload.generation_provider === "string"
        ? payload.generation_provider
        : streamedGenerationProvider,
    streamedGenerationModel:
      typeof payload.generation_model === "string"
        ? payload.generation_model
        : streamedGenerationModel,
    streamedGenerationUsage:
      payload.generation_usage && typeof payload.generation_usage === "object"
        ? (payload.generation_usage as typeof streamedGenerationUsage)
        : streamedGenerationUsage,
    streamedLlmDebug: mapChatLlmDebugRecord(payload.llm_debug) ?? streamedLlmDebug,
    streamedResponseDuration:
      typeof payload.response_duration_seconds === "number"
        ? payload.response_duration_seconds
        : streamedResponseDuration,
  };
}
