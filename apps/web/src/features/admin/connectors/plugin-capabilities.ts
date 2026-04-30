import type { ConnectorPluginRecord, ConnectorRecord } from "@/lib/api";

export function hasPluginAction(
  plugin: ConnectorPluginRecord | null | undefined,
  actionKey: string,
): boolean {
  if (!plugin) {
    return false;
  }
  return plugin.actions.some((action) => action.key === actionKey);
}

export function hasPluginResource(
  plugin: ConnectorPluginRecord | null | undefined,
  resourceKey: string,
): boolean {
  if (!plugin) {
    return false;
  }
  return plugin.resources.some((resource) => resource.key === resourceKey);
}

export function supportsFolderManagement(
  plugin: ConnectorPluginRecord | null | undefined,
): boolean {
  return (
    hasPluginResource(plugin, "folders")
    && hasPluginAction(plugin, "add-folder")
    && hasPluginAction(plugin, "remove-folder")
    && hasPluginAction(plugin, "sync-folder")
  );
}

export function getConnectorPlugin(
  connector: ConnectorRecord,
): ConnectorPluginRecord | null {
  return connector.plugin ?? null;
}

export function getPluginExtraString(
  plugin: ConnectorPluginRecord | null | undefined,
  key: string,
): string | null {
  const value = plugin?.extra?.[key];
  return typeof value === "string" ? value : null;
}

export function getPluginScopeCount(
  connector: ConnectorRecord,
  plugin: ConnectorPluginRecord | null | undefined,
): number | null {
  const configKey = getPluginExtraString(plugin, "scope_count_config_key");
  if (!configKey) {
    return null;
  }
  const value = connector.config_json[configKey];
  return Array.isArray(value) ? value.length : null;
}
