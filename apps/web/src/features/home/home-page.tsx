import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import {
  ArrowRight,
  BookOpen,
  LogIn,
  MessageSquare,
  ShieldCheck,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { beginOidcSignIn, useAuthCredentialsVersion } from "@/lib/auth";
import { useDevAuthActorId } from "@/lib/dev-auth";
import { useCurrentDictionary } from "@/lib/i18n";
import {
  canStartSsoSignIn,
  isSignedIn,
  isSsoConfigured,
} from "@/lib/session-auth";
import {
  initialSessionSummary,
  sessionSummaryQueryOptions,
} from "@/lib/session-query";
import { cn } from "@/lib/utils";

export function HomePage() {
  const dict = useCurrentDictionary();
  const t = dict.home;
  const authCredentialsVersion = useAuthCredentialsVersion();
  const devAuthActorId = useDevAuthActorId();
  const { data: session = initialSessionSummary } = useQuery(
    sessionSummaryQueryOptions({ authCredentialsVersion, devAuthActorId }),
  );
  const showSignIn = !isSignedIn(session);
  const signInAvailable = canStartSsoSignIn(session);

  const features = [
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
  ];

  return (
    <main className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8 lg:py-10">
      <div className="app-hero-shell overflow-hidden">
        <div className="grid xl:grid-cols-[1fr_320px]">
          {/* Left: identity, headline, description, CTAs */}
          <div className="relative flex flex-col gap-9 overflow-hidden p-8 py-10 sm:p-10 sm:py-12 xl:p-12 xl:py-14">
            <div
              aria-hidden
              className="pointer-events-none absolute inset-0 z-0"
            >
              {/* Dot-grid texture */}
              <div
                className="absolute inset-0 opacity-[0.10] dark:opacity-[0.05]"
                style={{
                  backgroundImage:
                    "radial-gradient(hsl(var(--foreground)) 1px, transparent 1px)",
                  backgroundSize: "20px 20px",
                }}
              />
            </div>

            {/* Text block */}
            <div className="relative z-10 space-y-6">
              <p className="font-mono text-[11px] uppercase tracking-[0.32em] text-muted-foreground">
                {t.eyebrow}
              </p>
              <h1 className="font-mono leading-[0.90] tracking-[-0.025em]">
                <span className="block text-[2.75rem] text-foreground sm:text-[3.5rem] xl:text-[4.5rem]">
                  {t.headlineLine1}
                </span>
                <span className="block text-[2.75rem] text-muted-foreground/40 sm:text-[3.5rem] xl:text-[4.5rem]">
                  {t.headlineLine2}
                </span>
              </h1>
              <p className="relative max-w-md text-sm leading-[1.8] text-muted-foreground sm:text-[0.9375rem]">
                {t.description}
              </p>
            </div>

            {/* CTA + trust note */}
            <div className="relative z-10 space-y-5">
              <div className="flex flex-wrap gap-3">
                {showSignIn ? (
                  <Button
                    className="h-11 gap-2 rounded-full px-6"
                    disabled={!signInAvailable}
                    onClick={() =>
                      void beginOidcSignIn({ provider: session.provider })
                    }
                  >
                    <LogIn className="h-4 w-4" aria-hidden />
                    {dict.common.sidebar.oidcSignInLabel}
                  </Button>
                ) : (
                  <>
                    <Button asChild className="h-11 gap-2 rounded-full px-6">
                      <Link
                        to="/chat"
                        search={{
                          thread: undefined,
                          message: undefined,
                          connectors: undefined,
                          lexical: undefined,
                        }}
                      >
                        {t.ctaChat}
                        <ArrowRight className="h-4 w-4" aria-hidden />
                      </Link>
                    </Button>
                  </>
                )}
              </div>
              <p className="font-mono text-[11px] leading-5 text-muted-foreground/55">
                {t.trustNote}
              </p>
            </div>
          </div>

          {/* Right: feature cells */}
          <div className="flex flex-col border-t border-border/60 xl:border-l xl:border-t-0">
            {features.map((feature, i) => (
              <div
                key={feature.label}
                className={cn(
                  "group flex flex-1 flex-col justify-center gap-3.5 p-6 xl:px-7 xl:py-6",
                  i < features.length - 1 && "border-b border-border/60",
                )}
              >
                <div className="flex items-center gap-3">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-border/60 bg-secondary/60 text-muted-foreground transition-colors duration-150 group-hover:border-primary/25 group-hover:bg-accent group-hover:text-accent-foreground">
                    <feature.icon className="h-3.5 w-3.5" aria-hidden />
                  </div>
                  <p className="text-sm font-semibold text-foreground">
                    {feature.label}
                  </p>
                </div>
                <p className="text-sm leading-6 text-muted-foreground">
                  {feature.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </main>
  );
}
