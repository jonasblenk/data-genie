import type { SearchLanguageId, SharedConnectorTypeId, SharedLlmProviderId } from "@data-genie/shared";

export type ConnectorType = SharedConnectorTypeId;
export type ConnectorCredentialAuthKind = "oauth" | "oauth_refresh_token" | "service_account";
export type ChatMode = "grounded" | "general";
export type LlmProviderId = SharedLlmProviderId;
export type SearchLanguage = SearchLanguageId;
export type ConnectorStatus =
  | "pending"
  | "active"
  | "error"
  | "disabled";

export type SyncJobStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled";

export type SyncJobDisplayStatus = SyncJobStatus | "stale" | "stopping";
