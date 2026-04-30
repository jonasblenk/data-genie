import type {
  ConnectorPluginActionRecord,
  ConnectorPluginAuthRecord,
  ConnectorPluginConfigFieldRecord,
  ConnectorPluginRecord,
  ConnectorPluginResourceRecord,
  ConnectorRecord,
} from "@/lib/api";
import type { Locale } from "@/lib/i18n";

type TranslationLeaf = {
  label?: string;
  placeholder?: string;
  help_text?: string;
  description?: string;
  connect_label?: string;
  reconnect_label?: string;
};

type PluginTranslations = {
  plugin?: TranslationLeaf;
  config_fields?: Record<string, TranslationLeaf>;
  actions?: Record<string, TranslationLeaf>;
  resources?: Record<string, TranslationLeaf>;
  auth?: TranslationLeaf;
  extra?: Record<string, unknown>;
};

function readExtraValue(extra: Record<string, unknown> | undefined, path: readonly string[]): unknown {
  let current: unknown = extra;
  for (const segment of path) {
    if (!current || typeof current !== "object") {
      return null;
    }
    current = (current as Record<string, unknown>)[segment];
  }
  return current;
}

function readPluginTranslations(plugin: ConnectorPluginRecord, locale: Locale): PluginTranslations | null {
  const i18n = plugin.extra?.i18n;
  if (!i18n || typeof i18n !== "object") {
    return null;
  }
  const localized = (i18n as Record<string, unknown>)[locale];
  if (localized && typeof localized === "object") {
    return localized as PluginTranslations;
  }
  const english = (i18n as Record<string, unknown>).en;
  return english && typeof english === "object" ? (english as PluginTranslations) : null;
}

function localizeConfigField(
  field: ConnectorPluginConfigFieldRecord,
  translations: PluginTranslations | null,
): ConnectorPluginConfigFieldRecord {
  const localized = translations?.config_fields?.[field.key];
  return {
    ...field,
    label: localized?.label ?? field.label ?? field.key,
    placeholder: localized?.placeholder ?? field.placeholder,
    help_text: localized?.help_text ?? field.help_text,
  };
}

function localizeAction(
  action: ConnectorPluginActionRecord,
  translations: PluginTranslations | null,
): ConnectorPluginActionRecord {
  const localized = translations?.actions?.[action.key];
  if (!localized) {
    return action;
  }
  return {
    ...action,
    label: localized.label ?? action.label,
    description: localized.description ?? action.description,
  };
}

function localizeResource(
  resource: ConnectorPluginResourceRecord,
  translations: PluginTranslations | null,
): ConnectorPluginResourceRecord {
  const localized = translations?.resources?.[resource.key];
  if (!localized) {
    return resource;
  }
  return {
    ...resource,
    label: localized.label ?? resource.label,
    description: localized.description ?? resource.description,
  };
}

function localizeAuth(
  auth: ConnectorPluginAuthRecord,
  translations: PluginTranslations | null,
): ConnectorPluginAuthRecord {
  const localized = translations?.auth;
  if (!localized) {
    return auth;
  }
  return {
    ...auth,
    connect_label: localized.connect_label ?? auth.connect_label,
    reconnect_label: localized.reconnect_label ?? auth.reconnect_label,
  };
}

export function localizePlugin(plugin: ConnectorPluginRecord, locale: Locale): ConnectorPluginRecord {
  const translations = readPluginTranslations(plugin, locale);
  return {
    ...plugin,
    label: translations?.plugin?.label ?? plugin.label,
    config_fields: plugin.config_fields.map((field) => localizeConfigField(field, translations)),
    auth: localizeAuth(plugin.auth, translations),
    actions: plugin.actions.map((action) => localizeAction(action, translations)),
    resources: plugin.resources.map((resource) => localizeResource(resource, translations)),
    extra: {
      ...plugin.extra,
      ...(translations?.extra ?? {}),
    },
  };
}

export function localizeConnector(
  connector: ConnectorRecord,
  pluginsById: Map<string, ConnectorPluginRecord>,
  locale: Locale,
): ConnectorRecord {
  const plugin = connector.plugin
    ? localizePlugin(connector.plugin, locale)
    : pluginsById.get(String(connector.plugin_id)) ?? null;
  return {
    ...connector,
    plugin,
  };
}

export function getPluginExtraString(
  plugin: ConnectorPluginRecord | null | undefined,
  path: readonly string[],
): string | null {
  if (!plugin) {
    return null;
  }
  const value = readExtraValue(plugin.extra, path);
  return typeof value === "string" ? value : null;
}
