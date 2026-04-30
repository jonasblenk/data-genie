import { CONNECTOR_TYPE_IDS, MANAGED_CONNECTOR_TYPE_IDS, type ManagedConnectorTypeId } from "@data-genie/shared";

export type VisibleConnectorType = ManagedConnectorTypeId;

type ParseSelectionOptions<T extends string> = {
  allowedOptions: readonly T[];
  defaultOptions?: readonly T[];
  noneValue?: string;
};

type SerializeSelectionOptions<T extends string> = {
  orderedOptions: readonly T[];
  allSelectedOptions?: readonly T[];
  noneValue?: string;
};

export const connectorOptions = [...MANAGED_CONNECTOR_TYPE_IDS] satisfies readonly VisibleConnectorType[];
export const allConnectorTypes = [...connectorOptions];
export const noConnectorTypes: VisibleConnectorType[] = [];

// Chat and search selection intentionally remain connector-type based.
// These filters represent persisted source domains for retrieval, while plugin
// identity augments admin/auth/action behavior on top of those domains.

export function normalizeSelectionValues<T extends string>(
  values: readonly unknown[],
  options: readonly T[],
): T[] {
  const normalized: T[] = [];
  const seen = new Set<T>();

  for (const value of values) {
    if (typeof value !== "string") {
      continue;
    }

    const candidate = value.trim() as T;
    if (!options.includes(candidate) || seen.has(candidate)) {
      continue;
    }

    seen.add(candidate);
    normalized.push(candidate);
  }

  return options.filter((option) => normalized.includes(option));
}

export function parseSelectionValue<T extends string>(
  value: string | undefined,
  options: ParseSelectionOptions<T>,
): T[] {
  const noneValue = options.noneValue ?? "none";
  const defaultOptions = [...(options.defaultOptions ?? options.allowedOptions)];

  if (!value) {
    return defaultOptions;
  }

  if (value === noneValue) {
    return [];
  }

  const requested = normalizeSelectionValues(value.split(","), options.allowedOptions);
  return requested.length === 0 ? defaultOptions : requested;
}

export function parseSelectionValuesFromFormData<T extends string>(
  values: FormDataEntryValue[] | string[],
  options: readonly T[],
): T[] {
  return normalizeSelectionValues(values, options);
}

export function serializeSelectionValue<T extends string>(
  values: readonly T[],
  options: SerializeSelectionOptions<T>,
): string | undefined {
  const noneValue = options.noneValue ?? "none";
  const allSelectedOptions = options.allSelectedOptions ?? options.orderedOptions;
  const normalized = normalizeSelectionValues(values, options.orderedOptions);

  if (normalized.length === 0) {
    return noneValue;
  }

  if (
    normalized.length === allSelectedOptions.length &&
    allSelectedOptions.every((option) => normalized.includes(option))
  ) {
    return undefined;
  }

  return normalized.join(",");
}

export function parseConnectorSelection(value: string | undefined): VisibleConnectorType[] {
  return parseSelectionValue(value, {
    allowedOptions: connectorOptions,
  });
}

export function normalizeConnectorSelection(value: string | undefined) {
  return serializeConnectorSelection(parseConnectorSelection(value));
}

export function parseConnectorSelectionFromFormData(
  values: FormDataEntryValue[] | string[],
): VisibleConnectorType[] {
  return parseSelectionValuesFromFormData(values, connectorOptions);
}

export function serializeConnectorSelection(values: readonly VisibleConnectorType[]) {
  return serializeSelectionValue(values, {
    orderedOptions: connectorOptions,
  });
}

export function parseChatThreadConnectorSelectionValue(value: string | undefined) {
  return parseSelectionValue(value, {
    allowedOptions: CONNECTOR_TYPE_IDS,
    defaultOptions: MANAGED_CONNECTOR_TYPE_IDS,
  });
}

export function serializeChatThreadConnectorSelectionValue(values: readonly string[]) {
  return serializeSelectionValue(values, {
    orderedOptions: CONNECTOR_TYPE_IDS,
    allSelectedOptions: MANAGED_CONNECTOR_TYPE_IDS,
  });
}

export function formatConnectorSummary({
  connectorTypes,
  connectorAllLabel,
  connectorNoneLabel,
  connectorTypeLabels,
}: {
  connectorTypes: readonly VisibleConnectorType[];
  connectorAllLabel: string;
  connectorNoneLabel: string;
  connectorTypeLabels: Record<VisibleConnectorType, string>;
}) {
  if (connectorTypes.length === 0) {
    return connectorNoneLabel;
  }

  if (connectorTypes.length === connectorOptions.length) {
    return connectorAllLabel;
  }

  return connectorTypes.map((connectorType) => connectorTypeLabels[connectorType]).join(", ");
}
