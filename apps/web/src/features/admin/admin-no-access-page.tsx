import { ArrowRight, BookOpen, Home, LockKeyhole, MessageSquare, ShieldCheck } from "lucide-react";

import { ErrorPage } from "@/src/features/error-page/error-page";
import { getDictionary, type Locale } from "@/lib/i18n";

export function AdminNoAccessPage({ locale }: { locale: Locale }) {
  const dict = getDictionary(locale);
  const t = dict.connectorsPage.accessDeniedPage;

  return (
    <ErrorPage
      eyebrow={dict.connectorsPage.badge}
      code="403"
      icon={LockKeyhole}
      headlineLine1={t.headlineLine1}
      headlineLine2={t.headlineLine2}
      description={t.description}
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
