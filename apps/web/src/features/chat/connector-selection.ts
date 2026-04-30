import type { ChatMode } from "@/lib/api";

export {
  allConnectorTypes,
  connectorOptions,
  formatConnectorSummary,
  normalizeConnectorSelection,
  noConnectorTypes,
  parseConnectorSelection,
  parseConnectorSelectionFromFormData,
  serializeConnectorSelection,
  type VisibleConnectorType,
} from "@/lib/connector-selection";

export const chatModes = ["grounded", "general"] as const satisfies readonly ChatMode[];

export function parseChatMode(value: string): ChatMode {
  return value === "general" ? "general" : "grounded";
}
