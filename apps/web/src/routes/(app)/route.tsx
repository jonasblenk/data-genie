import { Outlet, createFileRoute } from "@tanstack/react-router";
import { useEffect } from "react";

import { AppShell } from "@/components/app-shell";
import { getDictionary, useCurrentLocale } from "@/lib/i18n";

export const Route = createFileRoute("/(app)")({
  component: LocaleLayout,
});

function LocaleLayout() {
  const locale = useCurrentLocale();
  const dictionary = getDictionary(locale);

  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = dictionary.common.metadata.title;

    const descriptionTag = document.querySelector('meta[name="description"]');
    descriptionTag?.setAttribute("content", dictionary.common.metadata.description);
  }, [dictionary.common.metadata.description, dictionary.common.metadata.title, locale]);

  return (
    <AppShell locale={locale} dict={dictionary}>
      <Outlet />
    </AppShell>
  );
}
