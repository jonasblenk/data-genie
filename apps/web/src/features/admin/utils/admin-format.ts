import type { Dictionary } from "@/lib/i18n";
export function formatIdentityProvider(
  provider: string,
  labels: Dictionary["connectorsPage"]["users"]["providers"],
) {
  return labels[provider as keyof typeof labels] ?? provider;
}
