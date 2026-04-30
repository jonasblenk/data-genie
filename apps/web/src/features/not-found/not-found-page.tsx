import { ArrowRight, BookOpen, Home, MessageSquare, SearchX, ShieldCheck } from "lucide-react";

import { ErrorPage } from "@/src/features/error-page/error-page";
import { useCurrentDictionary } from "@/lib/i18n";

export function NotFoundPage() {
  const dict = useCurrentDictionary();
  const t = dict.notFound;

  return (
    <ErrorPage
      eyebrow={t.eyebrow}
      code="404"
      icon={SearchX}
      headlineLine1={t.headlineLine1}
      headlineLine2={t.headlineLine2}
      description={t.description}
      trustNote={t.trustNote}
      primaryAction={{ label: t.ctaHome, to: "/", icon: Home }}
      secondaryAction={{
        label: t.ctaChat,
        to: "/chat",
        icon: ArrowRight,
        variant: "outline",
        search: { thread: undefined, message: undefined, connectors: undefined, lexical: undefined },
      }}
      sidebarEyebrow={t.sidebarEyebrow}
      sidebarDescription={t.sidebarDescription}
      sidebarAction={{
        label: t.ctaSearch,
        to: "/search",
        search: { q: "", connectors: undefined, lexical: undefined },
      }}
      features={[
        {
          icon: MessageSquare,
          label: t.features.chat.label,
          description: t.features.chat.description,
        },
        {
          icon: BookOpen,
          label: t.features.search.label,
          description: t.features.search.description,
        },
        {
          icon: ShieldCheck,
          label: t.features.trust.label,
          description: t.features.trust.description,
        },
      ]}
    />
  );
}
