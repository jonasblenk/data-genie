import {
  parseChatThreadConnectorSelectionValue,
  serializeChatThreadConnectorSelectionValue,
} from "@/lib/connector-selection";

import type {
  ChatLlmDebugApiRecord,
  ChatLlmDebugRecord,
  ChatMode,
  ChatThreadPageApiRecord,
  ChatThreadPageRecord,
  ChatThreadApiRecord,
  ChatThreadDetailApiRecord,
  ChatThreadDetailRecord,
  ChatThreadRecord,
  ChatToolCallApiRecord,
  ChatToolCallRecord,
  ConnectorType,
} from "./types";

export function mapChatToolCallRecord(entry: ChatToolCallApiRecord): ChatToolCallRecord {
  return {
    id: entry.id ?? undefined,
    phase: entry.phase ?? undefined,
    toolName: entry.tool_name,
    connectorType: entry.connector_type,
    toolKind: entry.tool_kind ?? undefined,
    pluginId: entry.plugin_id ?? undefined,
    pluginLabel: entry.plugin_label ?? undefined,
    llmInitiated: entry.llm_initiated ?? undefined,
    arguments: entry.arguments ?? {},
    result: entry.result ?? undefined,
    resultSummary: entry.result_summary ?? undefined,
    approvalId: entry.approval_id ?? undefined,
    approvalStatus: entry.approval_status ?? undefined,
    searchResults: Array.isArray(entry.search_results)
      ? entry.search_results.map((result) => ({
          documentId: result.document_id ?? undefined,
          title: result.title,
          sourceUrl: result.source_url ?? undefined,
          score: typeof result.score === "number" ? result.score : undefined,
        }))
      : undefined,
    documentId: entry.document_id ?? undefined,
    title: entry.title ?? undefined,
    sourceUrl: entry.source_url ?? undefined,
    status: entry.status,
    startedAt: entry.started_at ?? undefined,
    completedAt: entry.completed_at ?? undefined,
    error: entry.error ?? undefined,
  };
}

export function mapChatLlmDebugRecord(payload: unknown): ChatLlmDebugRecord | null {
  if (!payload || typeof payload !== "object") {
    return null;
  }

  const candidate = payload as Record<string, unknown>;
  const developerPrompt =
    typeof candidate.developer_prompt === "string" ? candidate.developer_prompt : undefined;
  const userPrompt = typeof candidate.user_prompt === "string" ? candidate.user_prompt : undefined;
  const roundTripCount =
    typeof candidate.round_trip_count === "number" ? candidate.round_trip_count : undefined;
  const orchestrationPlan =
    candidate.orchestration_plan && typeof candidate.orchestration_plan === "object"
      ? (candidate.orchestration_plan as Record<string, unknown>)
      : undefined;
  const stepTimingsMs =
    candidate.step_timings_ms && typeof candidate.step_timings_ms === "object"
      ? Object.fromEntries(
          Object.entries(candidate.step_timings_ms as Record<string, unknown>).filter(
            (entry): entry is [string, number] => typeof entry[1] === "number",
          ),
        )
      : undefined;
  const stepBreakdowns =
    candidate.step_breakdowns && typeof candidate.step_breakdowns === "object"
      ? Object.fromEntries(
          Object.entries(candidate.step_breakdowns as Record<string, unknown>).filter(
            (entry): entry is [string, Array<Record<string, unknown>>] =>
              Array.isArray(entry[1]) && entry[1].every((item) => item && typeof item === "object"),
          ),
        )
      : undefined;
  const toolCalls =
    Array.isArray(candidate.tool_calls) && candidate.tool_calls.every((item) => item && typeof item === "object")
      ? (candidate.tool_calls as Array<Record<string, unknown>>)
      : undefined;
  const rounds = Array.isArray(candidate.rounds)
    ? candidate.rounds
        .filter((item): item is Record<string, unknown> => item !== null && typeof item === "object")
        .map((item) => ({
          round: typeof item.round === "number" ? item.round : 0,
          content: typeof item.content === "string" ? item.content : null,
          toolCallsRequested: Array.isArray(item.tool_calls_requested)
            ? item.tool_calls_requested.filter((t): t is string => typeof t === "string")
            : [],
          toolResponses: Array.isArray(item.tool_responses)
            ? item.tool_responses
                .filter((r): r is Record<string, unknown> => r !== null && typeof r === "object")
                .map((r) => ({
                  toolCallId: typeof r.tool_call_id === "string" ? r.tool_call_id : null,
                  content: typeof r.content === "string" ? r.content : "",
                }))
            : undefined,
        }))
    : undefined;

  if (
    developerPrompt === undefined &&
    userPrompt === undefined &&
    roundTripCount === undefined &&
    orchestrationPlan === undefined &&
    stepTimingsMs === undefined &&
    stepBreakdowns === undefined &&
    toolCalls === undefined &&
    rounds === undefined
  ) {
    return null;
  }

  return {
    developerPrompt,
    userPrompt,
    roundTripCount,
    orchestrationPlan,
    stepTimingsMs,
    stepBreakdowns,
    toolCalls,
    rounds,
  };
}

export function parseChatThreadConnectorSelection(
  value: string | undefined,
  mode: ChatMode,
): ConnectorType[] {
  if (mode === "general") {
    return [];
  }
  return parseChatThreadConnectorSelectionValue(value) as ConnectorType[];
}

export function serializeChatThreadConnectorSelection(
  mode: ChatMode,
  connectorTypes: ConnectorType[],
): string | undefined {
  if (mode === "general") {
    return undefined;
  }
  return serializeChatThreadConnectorSelectionValue(connectorTypes);
}

export function mapChatThreadRecord(entry: ChatThreadApiRecord): ChatThreadRecord {
  return {
    id: entry.id,
    pseudoId: entry.pseudo_id,
    title: entry.title,
    message: entry.message,
    mode: entry.chat_mode,
    connectors: serializeChatThreadConnectorSelection(entry.chat_mode, entry.connector_types),
    selectedModelKey: entry.selected_model_key,
    approvalId: entry.approval_id ?? undefined,
    createdAt: entry.created_at,
    updatedAt: entry.updated_at,
  };
}

export function mapChatThreadPageRecord(entry: ChatThreadPageApiRecord): ChatThreadPageRecord {
  return {
    items: entry.items.map(mapChatThreadRecord),
    nextCursor: entry.next_cursor,
    hasMore: entry.has_more,
  };
}

export function mapChatThreadDetailRecord(
  entry: ChatThreadDetailApiRecord,
): ChatThreadDetailRecord {
  return {
    ...mapChatThreadRecord(entry),
    messages: entry.messages.map((message) => ({
      id: message.id,
      role: message.role,
      content: message.content,
      citations: message.citations,
      toolCalls: (message.tool_calls ?? []).map(mapChatToolCallRecord),
      generationProvider: message.generation_provider ?? null,
      generationModel: message.generation_model ?? null,
      generationUsage: message.generation_usage ?? null,
      llmDebug: mapChatLlmDebugRecord(message.llm_debug as ChatLlmDebugApiRecord) ?? undefined,
      responseDurationSeconds: message.response_duration_seconds ?? null,
      createdAt: message.created_at,
    })),
  };
}
