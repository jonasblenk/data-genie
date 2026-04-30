import type { ConnectorRecord } from "@/lib/api";

export function readGoogleDriveFolderIds(
  connectorOrConfig: ConnectorRecord | Record<string, unknown> | null | undefined,
) {
  const rawConfig =
    connectorOrConfig && "config_json" in connectorOrConfig
      ? connectorOrConfig.config_json
      : connectorOrConfig;
  const config =
    rawConfig && typeof rawConfig === "object" ? (rawConfig as Record<string, unknown>) : undefined;
  const folderIds = config?.["folder_ids"];
  if (!Array.isArray(folderIds)) {
    return [] as string[];
  }
  return folderIds.filter((entry): entry is string => typeof entry === "string" && entry.length > 0);
}
