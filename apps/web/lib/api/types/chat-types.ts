import type { ManagedLlmProviderId } from "@data-genie/shared";

import type { SearchLanguage } from "./common-types";
import type { ChatMode, ConnectorType } from "./common-types";

export type ChatCitationRecord = {
  kind?: "retrieval" | "web";
  document_id: string | null;
  chunk_id: string | null;
  plugin_id?: string | null;
  plugin_label?: string | null;
  connector_type: ConnectorType | "web";
  title: string;
  source_url: string | null;
  citation_text: string | null;
  path?: string | null;
  snippet: string;
  score: number | null;
};

export type ChatGenerationUsageRecord = {
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
};

export type ChatLlmDebugRecord = {
  developerPrompt?: string;
  userPrompt?: string;
  roundTripCount?: number;
  orchestrationPlan?: Record<string, unknown>;
  stepTimingsMs?: Record<string, number>;
  stepBreakdowns?: Record<string, Array<Record<string, unknown>>>;
  toolCalls?: Array<Record<string, unknown>>;
  rounds?: Array<{
    round: number;
    content: string | null;
    toolCallsRequested: string[];
    toolResponses?: Array<{ toolCallId: string | null; content: string }>;
  }>;
};

export type ChatToolCallSearchResultRecord = {
  documentId?: string;
  title: string;
  sourceUrl?: string;
  score?: number;
};

export type ChatToolCallRecord = {
  id?: string;
  phase?: string;
  toolName: string;
  connectorType: string;
  toolKind?: string;
  pluginId?: string;
  pluginLabel?: string;
  llmInitiated?: boolean;
  arguments: Record<string, unknown>;
  result?: Record<string, unknown>;
  resultSummary?: string;
  approvalId?: string;
  approvalStatus?: string;
  searchResults?: ChatToolCallSearchResultRecord[];
  documentId?: string;
  title?: string;
  sourceUrl?: string;
  status: string;
  startedAt?: string;
  completedAt?: string;
  error?: string;
};

export type ChatStreamEventRecord =
  | { event: "run.started"; data: Record<string, unknown> }
  | { event: "retrieval.seed.completed"; data: Record<string, unknown> }
  | { event: "tool.call.started" | "tool.call.completed" | "tool.call.failed"; data: Record<string, unknown> }
  | { event: "answer.chunk"; data: { content?: string } & Record<string, unknown> }
  | { event: "answer.completed" | "run.completed" | "run.failed"; data: Record<string, unknown> };

export type ChatThreadRecord = {
  id: string;
  pseudoId: string;
  title: string | null;
  message: string;
  mode: ChatMode;
  connectors?: string;
  selectedModelKey?: string | null;
  approvalId?: string;
  createdAt: string;
  updatedAt: string;
};

export type ChatThreadPageRecord = {
  items: ChatThreadRecord[];
  nextCursor: string | null;
  hasMore: boolean;
};

export type ChatThreadMessageRecord = {
  id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  citations: ChatCitationRecord[];
  toolCalls: ChatToolCallRecord[];
  generationProvider: string | null;
  generationModel: string | null;
  generationUsage: ChatGenerationUsageRecord | null;
  llmDebug?: ChatLlmDebugRecord;
  responseDurationSeconds: number | null;
  createdAt: string;
};

export type ChatThreadDetailRecord = ChatThreadRecord & {
  messages: ChatThreadMessageRecord[];
};

export type ChatThreadApiRecord = {
  id: string;
  pseudo_id: string;
  title: string | null;
  message: string;
  chat_mode: ChatMode;
  // Chat thread source selection remains connector-type based on purpose.
  connector_types: ConnectorType[];
  selected_model_key: string | null;
  approval_id: string | null;
  created_at: string;
  updated_at: string;
};

export type ChatThreadPageApiRecord = {
  items: ChatThreadApiRecord[];
  next_cursor: string | null;
  has_more: boolean;
};

export type ChatToolCallApiRecord = {
  id?: string | null;
  phase?: string | null;
  tool_name: string;
  connector_type: string;
  tool_kind?: string | null;
  plugin_id?: string | null;
  plugin_label?: string | null;
  llm_initiated?: boolean | null;
  arguments?: Record<string, unknown> | null;
  result?: Record<string, unknown> | null;
  result_summary?: string | null;
  approval_id?: string | null;
  approval_status?: string | null;
  search_results?: Array<{
    document_id?: string | null;
    title: string;
    source_url?: string | null;
    score?: number | null;
  }> | null;
  document_id?: string | null;
  title?: string | null;
  source_url?: string | null;
  status: string;
  started_at?: string | null;
  completed_at?: string | null;
  error?: string | null;
};

export type ChatLlmDebugApiRecord = {
  developer_prompt?: string | null;
  user_prompt?: string | null;
  round_trip_count?: number | null;
  orchestration_plan?: Record<string, unknown> | null;
  step_timings_ms?: Record<string, unknown> | null;
  step_breakdowns?: Record<string, unknown> | null;
  tool_calls?: Array<Record<string, unknown>> | null;
} | null;

export type ChatThreadDetailApiRecord = ChatThreadApiRecord & {
  messages: Array<{
    id: string;
    role: "user" | "assistant" | "system" | "tool";
    content: string;
    citations: ChatCitationRecord[];
    llm_debug?: ChatLlmDebugApiRecord;
    generation_provider?: string | null;
    generation_model?: string | null;
    generation_usage?: ChatGenerationUsageRecord | null;
    response_duration_seconds?: number | null;
    tool_calls?: ChatToolCallApiRecord[];
    created_at: string;
  }>;
};

export type ChatSelectableModelRecord = {
  key: string;
  provider_id: ManagedLlmProviderId;
  label: string;
  model_id: string;
  supports_web_search?: boolean;
};

export type ChatSettingsRecord = {
  user_model_selection_enabled: boolean;
  default_model_key: string | null;
  available_models: ChatSelectableModelRecord[];
  general_web_search_supported: boolean;
};

export type SearchLanguageSettingsRecord = {
  available_search_languages: SearchLanguage[];
  default_search_languages: SearchLanguage[];
};
