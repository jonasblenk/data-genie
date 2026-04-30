import { useQuery } from "@tanstack/react-query";
import { CircleUserRound, LogOut, Menu, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useEffect, useState } from "react";

import { AppSelect } from "@/components/app-select";
import { GlobalToast } from "@/components/toast";
import { LocaleSwitcher } from "@/components/locale-switcher";
import { getSidebarSettingsItems, getSidebarUserSettingsItem, SidebarNav } from "@/components/sidebar-nav";
import { ThemeToggle } from "@/components/theme-toggle";
import {
  beginOidcSignIn,
  getStoredOidcBearerToken,
  signOutOidcSession,
  useAuthCredentialsVersion,
} from "@/lib/auth";
import { getApiBaseUrl, type SessionSummary } from "@/lib/api";
import {
  getEnabledDevAuthActorProfile,
  isDevAuthActorEnabled,
  persistDevAuthActor,
  type DevAuthActorId,
  useDevAuthActorId,
} from "@/lib/dev-auth";
import type { Dictionary, Locale } from "@/lib/i18n";
import { canStartSsoSignIn, isSignedIn, isSsoAuthenticated, isSsoConfigured } from "@/lib/session-auth";
import { initialSessionSummary, sessionSummaryQueryOptions } from "@/lib/session-query";
import { cn } from "@/lib/utils";

const desktopSidebarMediaQuery = "(min-width: 1024px)";

export function AppShell({
  children,
  locale,
  dict,
}: {
  children: React.ReactNode;
  locale: Locale;
  dict: Dictionary;
}) {
  const devAuthActorId = useDevAuthActorId();
  const authCredentialsVersion = useAuthCredentialsVersion();
  const devAuthActor = getEnabledDevAuthActorProfile(devAuthActorId);
  const [isDesktopViewport, setIsDesktopViewport] = useState(() =>
    typeof window !== "undefined" && window.matchMedia(desktopSidebarMediaQuery).matches,
  );
  const [desktopSidebarExpanded, setDesktopSidebarExpanded] = useState(true);
  const [mobileSidebarExpanded, setMobileSidebarExpanded] = useState(false);
  const { data: session = initialSessionSummary } = useQuery(
    sessionSummaryQueryOptions({
      authCredentialsVersion,
      devAuthActorId,
    }),
  );

  useEffect(() => {
    if (!session.tokenRejected || !getStoredOidcBearerToken()) {
      return;
    }
    void signOutOidcSession(getApiBaseUrl());
  }, [session.tokenRejected]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    const mediaQuery = window.matchMedia(desktopSidebarMediaQuery);
    const syncViewport = () => {
      setIsDesktopViewport(mediaQuery.matches);
    };

    syncViewport();
    mediaQuery.addEventListener("change", syncViewport);

    return () => {
      mediaQuery.removeEventListener("change", syncViewport);
    };
  }, []);


  const sidebarRailWidthClass = desktopSidebarExpanded ? "w-80" : "w-20 sm:w-24";
  const desktopSidebarToggleLabel = desktopSidebarExpanded
    ? dict.common.sidebar.collapseLabel
    : dict.common.sidebar.expandLabel;
  const mobileSidebarToggleLabel = mobileSidebarExpanded
    ? dict.common.sidebar.collapseLabel
    : dict.common.sidebar.expandLabel;
  const contentInset = isDesktopViewport
    ? (desktopSidebarExpanded ? "20rem" : "6rem")
    : "0px";

  function toggleSidebar() {
    if (isDesktopViewport) {
      setDesktopSidebarExpanded((current) => !current);
      return;
    }

    setMobileSidebarExpanded((current) => !current);
  }

  function handleSidebarNavigation() {
    if (!isDesktopViewport) {
      setMobileSidebarExpanded(false);
    }
  }

  return (
    <div className="flex h-screen overflow-hidden bg-transparent" style={{ "--dg-shell-content-inset": contentInset } as React.CSSProperties}>
      {isDesktopViewport ? (
        <aside className={cn("sticky top-0 z-20 h-screen shrink-0", sidebarRailWidthClass)}>
          <SidebarPanel
            locale={locale}
            dict={dict}
            session={session}
            devAuthActorId={devAuthActorId}
            devAuthActorName={devAuthActor?.displayName ?? null}
            devAuthActorEmail={devAuthActor?.email ?? null}
            devAuthActorIsAdmin={devAuthActor?.isAdmin ?? false}
            expanded={desktopSidebarExpanded}
            toggleLabel={desktopSidebarToggleLabel}
            onToggle={toggleSidebar}
            onNavigate={handleSidebarNavigation}
            className="relative h-screen w-full border-r border-border/60 bg-card/50 py-4 backdrop-blur-2xl transition-[width,padding] duration-200"
          />
        </aside>
      ) : (
        <header className="fixed inset-x-0 top-0 z-20 flex h-14 items-center justify-between border-b border-border/60 bg-card/50 px-4 backdrop-blur-2xl">
          <button
            type="button"
            aria-label={mobileSidebarToggleLabel}
            aria-expanded={mobileSidebarExpanded}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-transparent text-muted-foreground transition-colors duration-150 hover:border-border/60 hover:bg-secondary/70 hover:text-foreground"
            onClick={toggleSidebar}
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>
          <div className="flex items-center gap-2">
            <img
              src="/data-genie-light.svg"
              alt="Data Genie"
              className="h-9 w-9 rounded-xl object-cover dark:hidden"
            />
            <img
              src="/data-genie-dark.svg"
              alt="Data Genie"
              className="hidden h-9 w-9 rounded-xl object-cover dark:block"
            />
          </div>
        </header>
      )}

      {!isDesktopViewport ? (
        <>
          <button
            type="button"
            aria-label={mobileSidebarToggleLabel}
            aria-hidden={!mobileSidebarExpanded}
            className={cn(
              "fixed inset-0 z-40 bg-background/55 backdrop-blur-[2px] transition-opacity duration-200",
              mobileSidebarExpanded ? "pointer-events-auto opacity-100" : "pointer-events-none opacity-0",
            )}
            onClick={toggleSidebar}
          />
          <SidebarPanel
            locale={locale}
            dict={dict}
            session={session}
            devAuthActorId={devAuthActorId}
            devAuthActorName={devAuthActor?.displayName ?? null}
            devAuthActorEmail={devAuthActor?.email ?? null}
            devAuthActorIsAdmin={devAuthActor?.isAdmin ?? false}
            expanded
            toggleLabel={dict.common.sidebar.collapseLabel}
            onToggle={toggleSidebar}
            onNavigate={handleSidebarNavigation}
            className={cn(
              "fixed inset-y-0 left-0 z-50 w-[min(20rem,calc(100vw-1rem))] border-r border-border/60 bg-card/50 py-4 backdrop-blur-2xl transition-transform duration-200",
              mobileSidebarExpanded ? "translate-x-0" : "-translate-x-[calc(100%+1rem)]",
            )}
          />
        </>
      ) : null}

      <div className={cn("relative z-0 flex min-w-0 flex-1 flex-col overflow-hidden", !isDesktopViewport && "pt-14")}>{children}</div>
      <GlobalToast />
    </div>
  );
}

function SidebarPanel({
  locale,
  dict,
  session,
  devAuthActorId,
  devAuthActorName,
  devAuthActorEmail,
  devAuthActorIsAdmin,
  expanded,
  toggleLabel,
  onToggle,
  onNavigate,
  className,
}: {
  locale: Locale;
  dict: Dictionary;
  session: SessionSummary;
  devAuthActorId: DevAuthActorId;
  devAuthActorName: string | null;
  devAuthActorEmail: string | null;
  devAuthActorIsAdmin: boolean;
  expanded: boolean;
  toggleLabel: string;
  onToggle: () => void;
  onNavigate: () => void;
  className?: string;
}) {
  const devAuthActorEnabled = isDevAuthActorEnabled();
  const ssoAuthenticated = isSsoAuthenticated(session);
  const signedIn = isSignedIn(session);
  const signInAvailable = canStartSsoSignIn(session);
  const signedOut = !signedIn;
  const sessionEmail = session.userEmail ?? devAuthActorEmail;
  const sessionName = session.userDisplayName ?? devAuthActorName;
  const showFooterCard = signedIn || devAuthActorEnabled;
  const sidebarSettingsItems = getSidebarSettingsItems(
    dict,
    signedIn && (devAuthActorEnabled ? devAuthActorIsAdmin : true),
  );
  const sidebarUserSettingsItem = signedIn ? getSidebarUserSettingsItem(dict) : null;

  return (
    <div className={cn("relative flex flex-col overflow-hidden", className, expanded ? "px-4" : "px-3")}>
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-[0.10] dark:opacity-[0.05]"
        style={{
          backgroundImage: "radial-gradient(hsl(var(--foreground)) 1px, transparent 1px)",
          backgroundSize: "20px 20px",
        }}
      />
      <div className={cn("py-4", expanded ? "px-4" : "px-3")}>
        <div
          className={cn("flex items-center gap-2", expanded ? "justify-between" : "justify-center")}
        >
          <div className={cn("flex min-w-0 items-start gap-5", !expanded && "justify-center")}>
            <img
              src="/data-genie-light.svg"
              alt="Data Genie"
              className="h-10 w-10 shrink-0 rounded-xl object-cover dark:hidden"
            />
            <img
              src="/data-genie-dark.svg"
              alt="Data Genie"
              className="hidden h-10 w-10 shrink-0 rounded-xl object-cover dark:block"
            />
            <div className={cn("min-w-0", !expanded && "hidden")}>
              <p className="truncate font-mono text-[13px] uppercase tracking-[0.28em] text-foreground/90">
                Data Genie
              </p>
            </div>
          </div>
        </div>
      </div>

      <div className="mt-6 min-h-0 flex-1 overflow-hidden">
        <SidebarNav
          locale={locale}
          expanded={expanded}
          homeLabel={dict.common.nav.home}
          searchLabel={dict.common.nav.search}
          adminLabel={dict.common.nav.connectors}
          threadsLabel={dict.common.sidebar.threadsLabel}
          userSettingsItem={sidebarUserSettingsItem}
          newThreadLabel={dict.common.sidebar.newThreadLabel}
          chatLabel={dict.common.nav.chat}
          settingsItems={sidebarSettingsItems}
          onNavigate={onNavigate}
          signedOut={signedOut}
          onSignIn={signInAvailable ? () => void beginOidcSignIn({ provider: session.provider }) : undefined}
          signInDisabled={!signInAvailable}
        />
      </div>

      <div className={cn("mt-4 shrink-0 pb-1", expanded ? "space-y-3 px-1" : "w-full")}>
        {expanded ? (
          <>
            <div className="flex items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-2">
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
              <SidebarToggleButton expanded={expanded} label={toggleLabel} onClick={onToggle} />
            </div>

            {showFooterCard ? (
              <div className="rounded-2xl border border-border/60 bg-background/75 p-3">
                <>
                  {signedIn ? (
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex min-w-0 items-center gap-3">
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-border/60 bg-secondary/70 text-secondary-foreground">
                          {session.userProfileImageUrl ? (
                            <img
                              src={session.userProfileImageUrl}
                              alt={sessionName ?? sessionEmail ?? undefined}
                              className="h-full w-full rounded-full object-cover"
                              referrerPolicy="no-referrer"
                            />
                          ) : (
                            <CircleUserRound className="h-4 w-4" />
                          )}
                        </div>
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-foreground">
                            {sessionName}
                          </p>
                          <p className="truncate text-xs text-muted-foreground">
                            {sessionEmail}
                          </p>
                        </div>
                      </div>
                      {ssoAuthenticated ? (
                        <div className="shrink-0">
                          <button
                            type="button"
                            aria-label={dict.common.sidebar.oidcSignOutLabel}
                            className="flex h-8 w-8 items-center justify-center rounded-lg border border-transparent text-muted-foreground transition-colors duration-150 hover:border-border/60 hover:bg-secondary/70 hover:text-foreground"
                            onClick={() => void signOutOidcSession(getApiBaseUrl())}
                          >
                            <LogOut className="h-4 w-4" />
                          </button>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                  {devAuthActorEnabled ? (
                    <div className={cn(signedIn && "mt-3 space-y-2")}>
                      <div>
                        <p className="app-kicker">{dict.common.sidebar.devActorLabel}</p>
                        <AppSelect
                          name="devActor"
                          value={devAuthActorId}
                          ariaLabel={dict.common.sidebar.devActorLabel}
                          options={[
                            { value: "admin", label: dict.common.sidebar.devActorAdminLabel },
                            { value: "member", label: dict.common.sidebar.devActorMemberLabel },
                          ]}
                          size="compact"
                          onChange={(value) => persistDevAuthActor(value as DevAuthActorId)}
                        />
                      </div>
                    </div>
                  ) : null}
                </>
              </div>
            ) : null}
          </>
        ) : (
          <SidebarToggleButton expanded={expanded} label={toggleLabel} onClick={onToggle} />
        )}
      </div>
    </div>
  );
}

function SidebarToggleButton({
  expanded,
  label,
  onClick,
}: {
  expanded: boolean;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-expanded={expanded}
      title={label}
      className={cn(
        "app-select-shell shrink-0 justify-center focus-visible:outline-none focus-within:ring-0",
        expanded ? "h-8 w-8 rounded-md px-0" : "w-full rounded-xl px-3 py-2.5",
      )}
      onClick={onClick}
    >
      <span className="sr-only">{label}</span>
      {expanded ? (
        <PanelLeftClose className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
      ) : (
        <PanelLeftOpen className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
      )}
    </button>
  );
}
