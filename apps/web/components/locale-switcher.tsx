import { Globe } from "lucide-react";

import { AppSelect } from "@/components/app-select";
import { persistLocale } from "@/lib/i18n";

export function LocaleSwitcher({
  locale,
  label,
  englishShortLabel,
  germanShortLabel,
  englishLabel,
  germanLabel,
}: {
  locale: "en" | "de";
  label: string;
  englishShortLabel: string;
  germanShortLabel: string;
  englishLabel: string;
  germanLabel: string;
}) {
  return (
    <AppSelect
      name="locale"
      value={locale}
      ariaLabel={label}
      triggerLabel={locale === "en" ? englishShortLabel : germanShortLabel}
      size="compact"
      className="w-23 rounded-full"
      leadingIcon={<Globe className="h-3.5 w-3.5" aria-hidden="true" />}
      options={[
        { value: "en", label: englishLabel },
        { value: "de", label: germanLabel },
      ]}
      onChange={(nextLocale) => {
        persistLocale(nextLocale as "en" | "de");
      }}
    />
  );
}
