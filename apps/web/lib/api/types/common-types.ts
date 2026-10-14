import type { SharedLlmProviderId } from "@data-genie/shared";
// Source identifiers in pre-cleanup saved history are read as strings only.
export type ConnectorType = string;
export type ChatMode = "general";
export type LlmProviderId = SharedLlmProviderId;
