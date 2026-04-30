import { fetchEventSource } from "@microsoft/fetch-event-source";
import { buildApiAuthHeaders } from "@/lib/auth";

import {
  mapChatLlmDebugRecord,
  mapChatThreadPageRecord,
  mapChatThreadDetailRecord,
  mapChatThreadRecord,
  mapChatToolCallRecord,
  parseChatThreadConnectorSelection,
} from "./chat";
import { apiFetch, getApiBaseUrl } from "./core";
import type {
  ChatCitationRecord,
  ChatGenerationUsageRecord,
  ChatLlmDebugApiRecord,
  ChatLlmDebugRecord,
  ChatMode,
  ChatSettingsRecord,
  ChatStreamEventRecord,
  ChatThreadPageApiRecord,
  ChatThreadApiRecord,
  ChatThreadDetailApiRecord,
  ChatToolCallApiRecord,
  ChatToolCallRecord,
  ConnectorType,
} from "./types";

export async function getChatPreviewData({
  sessionId,
  message,
  chatMode,
  connectorTypes,
  searchLanguages,
  lexicalEnabled,
  webSearchEnabled,
  modelKey,
}: {
  sessionId?: string;
  message: string;
  chatMode: ChatMode;
  // Retrieval scope stays connector-type based even after the plugin cutover.
  connectorTypes: ConnectorType[];
  searchLanguages: string[];
  lexicalEnabled?: boolean;
  webSearchEnabled?: boolean;
  modelKey?: string | null;
}) {
  const requestStartedAt = typeof performance !== "undefined" ? performance.now() : Date.now();
  const apiBaseUrl = getApiBaseUrl();
  const normalizedMessage = message?.trim();

  if (!normalizedMessage) {
    return {
      apiBaseUrl,
      apiOnline: true,
      attempted: false,
      message: "",
      selectedModelKey: modelKey ?? null,
      chatMode,
      connectorTypes,
      noSourcesSelected: false,
      answer: "",
      answerMode: "idle",
      generationProvider: null as string | null,
      generationModel: null as string | null,
      generationUsage: null as ChatGenerationUsageRecord | null,
      generationError: null as string | null,
      llmDebug: null as ChatLlmDebugRecord | null,
      citations: [] as ChatCitationRecord[],
      toolCalls: [] as ChatToolCallRecord[],
      responseDurationSeconds: null as number | null,
    };
  }

  if (chatMode === "grounded" && connectorTypes.length === 0) {
    return {
      apiBaseUrl,
      apiOnline: true,
      attempted: true,
      message: normalizedMessage,
      selectedModelKey: modelKey ?? null,
      chatMode,
      connectorTypes,
      noSourcesSelected: true,
      answer: "",
      answerMode: "idle",
      generationProvider: null as string | null,
      generationModel: null as string | null,
      generationUsage: null as ChatGenerationUsageRecord | null,
      generationError: null as string | null,
      llmDebug: null as ChatLlmDebugRecord | null,
      citations: [] as ChatCitationRecord[],
      toolCalls: [] as ChatToolCallRecord[],
      responseDurationSeconds: null as number | null,
    };
  }

  try {
    const response = await apiFetch("/api/chat/query", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      cache: "no-store",
      body: JSON.stringify({
        session_id: sessionId ?? null,
        message: normalizedMessage,
        chat_mode: chatMode,
        max_citations: 10,
        connector_types: connectorTypes,
        search_languages: searchLanguages,
        lexical_enabled: lexicalEnabled ?? false,
        web_search_enabled: webSearchEnabled ?? false,
        model_key: modelKey ?? null,
      }),
    });

    if (!response.ok) {
      throw new Error("Chat API is not available.");
    }

    const payload = (await response.json()) as {
      session_id: string | null;
      selected_model_key?: string | null;
      message: string;
      answer: string;
      answer_mode: string;
      generation_provider: string | null;
      generation_model: string | null;
      generation_usage: ChatGenerationUsageRecord | null;
      generation_error: string | null;
      llm_debug?: ChatLlmDebugApiRecord;
      response_duration_seconds?: number | null;
      citations: ChatCitationRecord[];
      tool_calls?: ChatToolCallApiRecord[];
    };

    return {
      apiBaseUrl,
      apiOnline: true,
      attempted: true,
      sessionId: payload.session_id,
      selectedModelKey: payload.selected_model_key ?? modelKey ?? null,
      message: payload.message,
      chatMode,
      connectorTypes,
      noSourcesSelected: false,
      answer: payload.answer,
      answerMode: payload.answer_mode,
      generationProvider: payload.generation_provider,
      generationModel: payload.generation_model,
      generationUsage: payload.generation_usage,
      generationError: payload.generation_error,
      llmDebug: mapChatLlmDebugRecord(payload.llm_debug),
      responseDurationSeconds:
        payload.response_duration_seconds ??
        Math.max(
          0,
          (typeof performance !== "undefined" ? performance.now() : Date.now()) - requestStartedAt,
        ) / 1000,
      citations: payload.citations,
      toolCalls: (payload.tool_calls ?? []).map(mapChatToolCallRecord),
    };
  } catch {
    return {
      apiBaseUrl,
      apiOnline: false,
      attempted: true,
      sessionId: sessionId ?? null,
      selectedModelKey: modelKey ?? null,
      message: normalizedMessage,
      chatMode,
      connectorTypes,
      noSourcesSelected: false,
      answer: "",
      answerMode: "offline",
      generationProvider: null as string | null,
      generationModel: null as string | null,
      generationUsage: null as ChatGenerationUsageRecord | null,
      generationError: null as string | null,
      llmDebug: null as ChatLlmDebugRecord | null,
      citations: [] as ChatCitationRecord[],
      toolCalls: [] as ChatToolCallRecord[],
      responseDurationSeconds: null as number | null,
    };
  }
}

export async function streamChatPreviewData({
  sessionId,
  message,
  chatMode,
  connectorTypes,
  searchLanguages,
  lexicalEnabled,
  webSearchEnabled,
  modelKey,
  onEvent,
}: {
  sessionId?: string;
  message?: string;
  chatMode: ChatMode;
  // Retrieval scope stays connector-type based even after the plugin cutover.
  connectorTypes: ConnectorType[];
  searchLanguages: string[];
  lexicalEnabled?: boolean;
  webSearchEnabled?: boolean;
  modelKey?: string | null;
  onEvent: (event: ChatStreamEventRecord) => void;
}) {
  const requestStartedAt = typeof performance !== "undefined" ? performance.now() : Date.now();
  const apiBaseUrl = getApiBaseUrl();
  const normalizedMessage = message?.trim();
  let finalPayload: Awaited<ReturnType<typeof getChatPreviewData>> | null = null;

  await fetchEventSource(`${apiBaseUrl}/api/chat/query-stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...buildApiAuthHeaders(),
    },
    credentials: "include",
    openWhenHidden: true,
    body: JSON.stringify({
      session_id: sessionId ?? null,
      message: normalizedMessage,
      chat_mode: chatMode,
      max_citations: 10,
      connector_types: connectorTypes,
      search_languages: searchLanguages,
      lexical_enabled: lexicalEnabled ?? false,
      web_search_enabled: webSearchEnabled ?? false,
      model_key: modelKey ?? null,
    }),
    async onopen(response) {
      if (!response.ok) {
        throw new Error("Chat stream is not available.");
      }
    },
    onmessage(messageEvent) {
      const eventName = (messageEvent.event || "message") as ChatStreamEventRecord["event"];
      const payload = messageEvent.data
        ? (JSON.parse(messageEvent.data) as Record<string, unknown>)
        : {};
      onEvent({ event: eventName, data: payload } as ChatStreamEventRecord);

      if (eventName === "answer.completed" || eventName === "run.completed") {
        finalPayload = {
          apiBaseUrl,
          apiOnline: true,
          attempted: true,
          sessionId: typeof payload.session_id === "string" ? payload.session_id : sessionId ?? null,
          selectedModelKey:
            typeof payload.selected_model_key === "string"
              ? payload.selected_model_key
              : modelKey ?? null,
          message: typeof payload.message === "string" ? payload.message : (normalizedMessage ?? ""),
          chatMode,
          connectorTypes,
          noSourcesSelected: false,
          answer: typeof payload.answer === "string" ? payload.answer : "",
          answerMode:
            typeof payload.answer_mode === "string" ? payload.answer_mode : "grounded_summary",
          generationProvider:
            typeof payload.generation_provider === "string" ? payload.generation_provider : null,
          generationModel:
            typeof payload.generation_model === "string" ? payload.generation_model : null,
          generationUsage:
            payload.generation_usage && typeof payload.generation_usage === "object"
              ? (payload.generation_usage as ChatGenerationUsageRecord)
              : null,
          generationError:
            typeof payload.generation_error === "string" ? payload.generation_error : null,
          llmDebug: mapChatLlmDebugRecord(payload.llm_debug),
          responseDurationSeconds:
            typeof payload.response_duration_seconds === "number"
              ? payload.response_duration_seconds
              : Math.max(
                  0,
                  (typeof performance !== "undefined" ? performance.now() : Date.now()) -
                    requestStartedAt,
                ) / 1000,
          citations: Array.isArray(payload.citations)
            ? (payload.citations as ChatCitationRecord[])
            : [],
          toolCalls: Array.isArray(payload.tool_calls)
            ? payload.tool_calls.map((entry) =>
                mapChatToolCallRecord(entry as ChatToolCallApiRecord),
              )
            : [],
        };
      }

      if (eventName === "run.failed") {
        throw new Error(
          typeof payload.error === "string" ? payload.error : "Chat stream failed.",
        );
      }
    },
    onerror(error) {
      throw error;
    },
  });

  if (!finalPayload) {
    throw new Error("Chat stream completed without a final payload.");
  }

  return finalPayload;
}

export async function listChatThreads(input?: { cursor?: string | null; limit?: number }) {
  const searchParams = new URLSearchParams();
  if (input?.cursor) {
    searchParams.set("cursor", input.cursor);
  }
  if (input?.limit) {
    searchParams.set("limit", String(input.limit));
  }

  const response = await apiFetch(`/api/chat/sessions${searchParams.size ? `?${searchParams.toString()}` : ""}`, {
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error("Chat sessions are not available.");
  }

  return mapChatThreadPageRecord((await response.json()) as ChatThreadPageApiRecord);
}

export async function createChatThread(input?: {
  pseudoId?: string;
  message?: string;
  mode?: ChatMode;
  connectors?: string;
  modelKey?: string | null;
}) {
  const response = await apiFetch("/api/chat/sessions", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    cache: "no-store",
    body: JSON.stringify({
      pseudo_id: input?.pseudoId,
      message: input?.message ?? "",
      chat_mode: input?.mode ?? "grounded",
      connector_types: parseChatThreadConnectorSelection(
        input?.connectors,
        input?.mode ?? "grounded",
      ),
      model_key: input?.modelKey ?? null,
    }),
  });
  if (!response.ok) {
    throw new Error("Chat session could not be created.");
  }
  return mapChatThreadRecord((await response.json()) as ChatThreadApiRecord);
}

export async function updateChatThread(
  threadId: string,
  input: {
    title?: string | null;
    message?: string;
    mode?: ChatMode;
    connectors?: string;
    modelKey?: string | null;
  },
) {
  const response = await apiFetch(`/api/chat/sessions/${threadId}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
    },
    cache: "no-store",
    body: JSON.stringify({
      title: input.title,
      message: input.message,
      chat_mode: input.mode,
      connector_types:
        input.mode === undefined
          ? undefined
          : parseChatThreadConnectorSelection(input.connectors, input.mode),
      model_key: input.modelKey,
    }),
  });
  if (!response.ok) {
    throw new Error("Chat session could not be updated.");
  }
  return mapChatThreadRecord((await response.json()) as ChatThreadApiRecord);
}

export async function deleteChatThread(threadId: string) {
  const response = await apiFetch(`/api/chat/sessions/${threadId}`, {
    method: "DELETE",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error("Chat session could not be deleted.");
  }
}

export async function getChatThreadDetail(threadId: string) {
  const response = await apiFetch(`/api/chat/sessions/${threadId}`, {
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error("Chat session detail is not available.");
  }
  return mapChatThreadDetailRecord((await response.json()) as ChatThreadDetailApiRecord);
}

export async function getChatSettings() {
  const response = await apiFetch("/api/chat/settings", {
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error("Chat settings are not available.");
  }
  return (await response.json()) as ChatSettingsRecord;
}
