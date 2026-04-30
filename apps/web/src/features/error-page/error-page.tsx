import { Link } from "@tanstack/react-router";
import type { LucideIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type ErrorPageFeature = {
  icon: LucideIcon;
  label: string;
  description: string;
};

type ErrorPageAction = {
  label: string;
  to: string;
  variant?: "default" | "outline";
  icon?: LucideIcon;
  search?: Record<string, unknown>;
};

export function ErrorPage({
  eyebrow,
  code,
  icon: Icon,
  headlineLine1,
  headlineLine2,
  description,
  trustNote,
  primaryAction,
  secondaryAction,
  sidebarEyebrow,
  sidebarDescription,
  sidebarAction,
  features,
}: {
  eyebrow: string;
  code: string;
  icon: LucideIcon;
  headlineLine1: string;
  headlineLine2: string;
  description: string;
  trustNote?: string;
  primaryAction: ErrorPageAction;
  secondaryAction: ErrorPageAction;
  sidebarEyebrow: string;
  sidebarDescription: string;
  sidebarAction: ErrorPageAction;
  features: ErrorPageFeature[];
}) {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-6xl items-center px-4 py-6 sm:px-6 sm:py-8 lg:px-8 lg:py-10">
      <div className="app-shell-card w-full overflow-hidden">
        <div className="grid xl:grid-cols-[1fr_320px]">
          <div className="relative flex flex-col gap-9 overflow-hidden p-8 py-10 sm:p-10 sm:py-12 xl:p-12 xl:py-14">
            <div
              aria-hidden
              className="pointer-events-none absolute bottom-0 left-0 h-72 w-72 rounded-full bg-primary/8 blur-3xl dark:bg-primary/12"
            />
            <div
              aria-hidden
              className="pointer-events-none absolute inset-0 opacity-[0.10] dark:opacity-[0.05]"
              style={{
                backgroundImage:
                  "radial-gradient(hsl(var(--foreground)) 1px, transparent 1px)",
                backgroundSize: "20px 20px",
              }}
            />

            <div className="relative space-y-6">
              <div className="flex flex-wrap items-center gap-3">
                <p className="font-mono text-[11px] uppercase tracking-[0.32em] text-muted-foreground">
                  {eyebrow}
                </p>
                <span className="rounded-full border border-border/60 bg-background/80 px-3 py-1 font-mono text-[11px] uppercase tracking-[0.18em] text-muted-foreground">
                  {code}
                </span>
              </div>

              <div className="flex items-center gap-4">
                <div className="app-icon-chip h-12 w-12 rounded-2xl">
                  <Icon className="h-5 w-5" aria-hidden />
                </div>
                <p className="font-mono text-[clamp(3rem,10vw,6.5rem)] leading-none tracking-[-0.08em] text-foreground/90">
                  {code}
                </p>
              </div>

              <h1 className="font-mono leading-[0.90] tracking-[-0.025em]">
                <span className="block text-[2.75rem] text-foreground sm:text-[3.5rem] xl:text-[4.5rem]">
                  {headlineLine1}
                </span>
                <span className="block text-[2.75rem] text-muted-foreground/40 sm:text-[3.5rem] xl:text-[4.5rem]">
                  {headlineLine2}
                </span>
              </h1>

              <p className="relative max-w-md text-sm leading-[1.8] text-muted-foreground sm:text-[0.9375rem]">
                {description}
              </p>
            </div>

            <div className="relative space-y-5">
              <div className="flex flex-wrap gap-3">
                <ErrorPageActionButton action={primaryAction} />
                <ErrorPageActionButton action={secondaryAction} />
              </div>
              {trustNote && (
                <p className="font-mono text-[11px] leading-5 text-muted-foreground/55">
                  {trustNote}
                </p>
              )}
            </div>
          </div>

          <div className="flex flex-col border-t border-border/60 xl:border-l xl:border-t-0">
            <div className="border-b border-border/60 p-6 xl:px-7 xl:py-6">
              <p className="font-mono text-[11px] uppercase tracking-[0.32em] text-muted-foreground">
                {sidebarEyebrow}
              </p>
              <p className="mt-3 text-sm leading-6 text-muted-foreground">{sidebarDescription}</p>
              <Button variant="outline" asChild className="mt-5 h-10 rounded-full px-5">
                <Link to={sidebarAction.to} search={sidebarAction.search as never}>
                  {sidebarAction.label}
                </Link>
              </Button>
            </div>

            {features.map((feature, index) => (
              <div
                key={feature.label}
                className={cn(
                  "group flex flex-1 flex-col justify-center gap-3.5 p-6 xl:px-7 xl:py-6",
                  index < features.length - 1 && "border-b border-border/60",
                )}
              >
                <div className="flex items-center gap-3">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-border/60 bg-secondary/60 text-muted-foreground transition-colors duration-150 group-hover:border-primary/25 group-hover:bg-accent group-hover:text-accent-foreground">
                    <feature.icon className="h-3.5 w-3.5" aria-hidden />
                  </div>
                  <p className="text-sm font-semibold text-foreground">{feature.label}</p>
                </div>
                <p className="text-sm leading-6 text-muted-foreground">{feature.description}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </main>
  );
}

function ErrorPageActionButton({ action }: { action: ErrorPageAction }) {
  const Icon = action.icon;

  return (
    <Button variant={action.variant ?? "default"} asChild className="h-11 gap-2 rounded-full px-6">
      <Link to={action.to} search={action.search as never}>
        {action.label}
        {Icon ? <Icon className="h-4 w-4" aria-hidden /> : null}
      </Link>
    </Button>
  );
}
