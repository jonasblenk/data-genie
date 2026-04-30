import type { ConnectorRecord, SyncJobRecord } from "@/lib/api";

export type AdminTabId =
  | "status"
  | "connectors"
  | "synchronization"
  | "providers"
  | "embeddings"
  | "users"
  | "documents";

export type ConnectorJobRow = {
  connectorId: string;
  connectorName: string;
  connectorType: ConnectorRecord["connector_type"];
  connectorLabel: string;
  job: SyncJobRecord;
};
