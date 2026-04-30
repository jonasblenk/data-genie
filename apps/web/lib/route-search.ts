export function readSearchString(search: Record<string, unknown>, key: string) {
  return typeof search[key] === "string" ? search[key] : "";
}

export function readOptionalSearchString(search: Record<string, unknown>, key: string) {
  return typeof search[key] === "string" ? search[key] : undefined;
}

export function readSearchLiteral<T extends string>(
  search: Record<string, unknown>,
  key: string,
  literal: T,
) {
  return search[key] === literal ? literal : undefined;
}
