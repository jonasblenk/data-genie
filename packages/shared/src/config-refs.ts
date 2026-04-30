export const ENV_REFERENCE_PREFIX = "env:";

export function parseEnvReference(value: string | null | undefined): string | null {
  if (!value) {
    return null;
  }
  const normalized = value.trim();
  if (!normalized.toLowerCase().startsWith(ENV_REFERENCE_PREFIX)) {
    return null;
  }
  const envVarName = normalized.slice(ENV_REFERENCE_PREFIX.length).trim();
  return envVarName || null;
}

export function isEnvReference(value: string | null | undefined): boolean {
  return parseEnvReference(value) !== null;
}

export function toEnvReference(value: string | null | undefined): string | null {
  const normalized = value?.trim() ?? "";
  return normalized ? `${ENV_REFERENCE_PREFIX}${normalized}` : null;
}