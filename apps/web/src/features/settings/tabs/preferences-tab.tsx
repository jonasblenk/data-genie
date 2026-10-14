import { LocaleSwitcher } from "@/components/locale-switcher";
import { ThemeToggle } from "@/components/theme-toggle";
import type { Dictionary, Locale } from "@/lib/i18n";
export function PreferencesTab({
  dict,
  locale,
}: {
  dict: Dictionary;
  locale: Locale;
}) {
  return (
    <section className="app-shell-card p-5">
      <h2 className="text-sm font-semibold">
        {dict.settings.tabs.preferences}
      </h2>
      <div className="mt-5 flex flex-wrap items-center gap-4">
        <ThemeToggle
          label={dict.common.theme.label}
          lightLabel={dict.common.theme.switchToLight}
          darkLabel={dict.common.theme.switchToDark}
        />
        <LocaleSwitcher
          locale={locale}
          label={dict.common.locale.label}
          englishShortLabel={dict.common.locale.englishShort}
          germanShortLabel={dict.common.locale.germanShort}
          englishLabel={dict.common.locale.english}
          germanLabel={dict.common.locale.german}
        />
      </div>
    </section>
  );
}
