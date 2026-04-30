import { useEffect, useState } from "react";
import { isEnvReference, type ManagedConnectorTypeId } from "@data-genie/shared";
import type { ConnectorCredentialAuthKind, ConnectorPluginRecord } from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";

import { SettingsField } from "@/components/settings-field";

export type FlashTone = "success" | "error";

export type FlashState = {
  title: string;
  body: string;
  tone: FlashTone;
};

export type ManagedConnectorType = ManagedConnectorTypeId;

export function renderConnectorFields({
  plugin,
  disabled,
  defaultConfig,
  mode,
}: {
  plugin: ConnectorPluginRecord;
  disabled: boolean;
  defaultConfig?: Record<string, unknown>;
  mode: "create" | "edit";
}) {
  const fields = plugin.config_fields.filter((field) =>
    mode === "create" ? field.show_in_create !== false : field.show_in_edit !== false,
  );
  return (
    <>
      {fields.map((field) => (
        <FormBackedSettingsField
          key={field.key}
          name={field.input_name}
          label={field.label ?? field.key}
          disabled={disabled}
          initialValue={readConfigInputValue(defaultConfig, field.key, field.input_type)}
          placeholder={field.placeholder ?? undefined}
          hint={field.help_text ?? undefined}
        />
      ))}
    </>
  );
}

function FormBackedSettingsField({
  name,
  label,
  disabled,
  initialValue,
  placeholder,
  hint,
  secret = false,
}: {
  name: string;
  label: string;
  disabled: boolean;
  initialValue: string;
  placeholder?: string;
  hint?: string;
  secret?: boolean;
}) {
  const [value, setValue] = useState(initialValue);

  useEffect(() => {
    setValue(initialValue);
  }, [initialValue]);

  return (
    <SettingsField
      name={name}
      label={label}
      hint={hint}
      value={value}
      onChange={setValue}
      placeholder={placeholder}
      disabled={disabled}
      secret={secret}
    />
  );
}

export function buildConnectorConfigFromForm({
  plugin,
  formData,
  existingConfig,
  validationTitle,
}: {
  plugin: ConnectorPluginRecord;
  formData: FormData;
  existingConfig?: Record<string, unknown>;
  validationTitle: string;
}):
  | { ok: true; value: Record<string, unknown> }
  | { ok: false; flash: FlashState } {
  const nextConfig: Record<string, unknown> = { ...(existingConfig ?? {}) };
  const fieldValues = new Map<string, string | string[]>();

  for (const field of plugin.config_fields) {
    const value = formData.has(field.input_name)
      ? readSubmittedValue(formData, field.input_name, field.input_type)
      : readConfigEntry(existingConfig, field.key, field.input_type);
    fieldValues.set(field.key, value);
    nextConfig[field.key] = value;
  }

  for (const field of plugin.config_fields) {
    const value = fieldValues.get(field.key);
    const fieldLabel = field.label ?? field.key;
    if (field.required && !field.required_group && !hasConfigValue(value)) {
      return {
        ok: false,
        flash: {
          title: validationTitle,
          body: `${plugin.label} requires "${fieldLabel}".`,
          tone: "error",
        },
      };
    }
  }

  const requiredGroups = new Set(
    plugin.config_fields
      .map((field) => field.required_group)
      .filter((value): value is string => typeof value === "string" && value.length > 0),
  );
  for (const group of requiredGroups) {
    const groupFields = plugin.config_fields.filter((field) => field.required_group === group);
    const hasAnyValue = groupFields.some((field) => hasConfigValue(fieldValues.get(field.key)));
    if (!hasAnyValue) {
      const labels = groupFields.map((field) => `"${field.label ?? field.key}"`).join(" or ");
      return {
        ok: false,
        flash: {
          title: validationTitle,
          body: `${plugin.label} requires ${labels}.`,
          tone: "error",
        },
      };
    }
  }

  return { ok: true, value: nextConfig };
}

export function buildCredentialAuthKindOptions({
  plugin,
  dictionary,
}: {
  plugin: ConnectorPluginRecord;
  dictionary: Dictionary;
}) {
  const supportedKinds = getSupportedCredentialAuthKinds(plugin);
  return [
    ...(plugin.auth.kind === "credential" && supportedKinds.length > 0
      ? []
      : [
          {
            label: dictionary.connectorsPage.createForm.noCredential,
            value: "",
          },
        ]),
    ...supportedKinds.map((authKind) => ({
      label: formatCredentialAuthKindLabel(authKind, dictionary),
      value: authKind,
    })),
  ];
}

export function getInitialCredentialAuthKind(
  plugin: ConnectorPluginRecord,
  existingAuthKind?: string | null,
): ConnectorCredentialAuthKind | "" {
  const supportedKinds = getSupportedCredentialAuthKinds(plugin);
  if (
    existingAuthKind &&
    supportedKinds.includes(existingAuthKind as ConnectorCredentialAuthKind)
  ) {
    return existingAuthKind as ConnectorCredentialAuthKind;
  }
  if (plugin.auth.kind === "credential" && supportedKinds.length === 1) {
    return supportedKinds[0] as ConnectorCredentialAuthKind;
  }
  return "";
}

export function getSupportedCredentialAuthKinds(
  plugin: ConnectorPluginRecord,
): ConnectorCredentialAuthKind[] {
  return plugin.supported_auth_kinds as ConnectorCredentialAuthKind[];
}

export function formatCredentialAuthKindLabel(authKind: string, dictionary: Dictionary) {
  if (authKind === "oauth" || authKind === "oauth_refresh_token" || authKind === "service_account") {
    return dictionary.connectorsPage.credentialAuthKinds[authKind];
  }
  return authKind;
}

export function hasValidCredentialInput(
  authKind: ConnectorCredentialAuthKind | "",
  credentialValue: string,
  plugin: ConnectorPluginRecord,
) {
  if (plugin.auth.kind === "oauth") {
    return !authKind && !credentialValue;
  }
  if (!authKind && !credentialValue) {
    return plugin.auth.kind !== "credential";
  }
  if (!authKind) {
    return false;
  }
  return Boolean(credentialValue) && getSupportedCredentialAuthKinds(plugin).includes(authKind);
}

function parseDelimitedInput(value: string) {
  return value
    .split(",")
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0);
}

function parseDelimitedOrEnvInput(value: string): string | string[] {
  const normalized = value.trim();
  if (isEnvReference(normalized)) {
    return normalized;
  }
  return parseDelimitedInput(normalized);
}

function hasConfigValue(value: unknown) {
  if (typeof value === "string") {
    return value.trim().length > 0;
  }
  if (Array.isArray(value)) {
    return value.length > 0;
  }
  return false;
}

function readSubmittedValue(formData: FormData, formKey: string, inputType: string) {
  const rawValue = String(formData.get(formKey) ?? "");
  return inputType === "string_list" ? parseDelimitedOrEnvInput(rawValue) : rawValue.trim();
}

function readConfigString(config: Record<string, unknown> | undefined, key: string) {
  const value = config?.[key];
  return typeof value === "string" ? value : "";
}

function readConfigStringArray(config: Record<string, unknown> | undefined, key: string) {
  const value = config?.[key];
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((entry): entry is string => typeof entry === "string" && entry.length > 0);
}

function readConfigEntry(config: Record<string, unknown> | undefined, key: string, inputType: string) {
  if (inputType === "string_list") {
    const value = config?.[key];
    if (typeof value === "string") {
      return value;
    }
    return readConfigStringArray(config, key);
  }
  return readConfigString(config, key);
}

function readConfigInputValue(config: Record<string, unknown> | undefined, key: string, inputType: string) {
  const value = readConfigEntry(config, key, inputType);
  if (typeof value === "string") {
    return value;
  }
  return value.join(", ");
}
