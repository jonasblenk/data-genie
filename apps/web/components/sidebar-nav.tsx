import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import {
  ChevronDown,
  ChevronUp,
  Home,
  LogIn,
  MessageSquareText,
  MoreVertical,
  PencilLine,
  Plus,
  Search,
  Settings,
  Trash2,
  ShieldCog,
} from "lucide-react";

import {
  OverflowMenuItem,
  OverflowMenuPanel,
} from "@/components/ui/overflow-menu";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { ConfirmationDialog, TextInputDialog } from "@/components/ui/dialog";
import { getAdminNavigationItems } from "@/src/features/admin/admin-navigation";
import {
  deleteChatThread,
  updateChatThread,
  useChatThreads,
} from "@/lib/chat-threads";
import { getDictionary, type Dictionary } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export function SidebarNav({
  locale,
  expanded,
  homeLabel,
  searchLabel,
  adminLabel,
  threadsLabel,
  userSettingsItem,
  newThreadLabel,
  chatLabel,
  settingsItems,
  onNavigate,
  signedOut = false,
  onSignIn,
  signInDisabled = false,
}: {
  locale: "en" | "de";
  expanded: boolean;
  homeLabel: string;
  searchLabel: string;
  adminLabel: string;
  threadsLabel: string;
  userSettingsItem: SidebarSettingsItem | null;
  newThreadLabel: string;
  chatLabel: string;
  settingsItems: SidebarSettingsItem[];
  onNavigate?: () => void;
  signedOut?: boolean;
  onSignIn?: () => void;
  signInDisabled?: boolean;
}) {
  const location = useRouterState({
    select: (state) => state.location,
  });
  const navigate = useNavigate();
  const { threads, hasNextPage, isFetchingNextPage, fetchNextPage } =
    useChatThreads();
  const dict = getDictionary(locale);
  const sidebarText = dict.common.sidebar;
  const [openThreadMenu, setOpenThreadMenu] = useState<{
    threadId: string;
    x: number;
    y: number;
  } | null>(null);
  const [renameThreadItem, setRenameThreadItem] = useState<{
    threadId: string;
    fullLabel: string;
  } | null>(null);
  const [deleteThreadItem, setDeleteThreadItem] = useState<{
    threadId: string;
    fullLabel: string;
  } | null>(null);
  const threadScrollRef = useRef<HTMLDivElement | null>(null);
  const [showThreadScrollUpArrow, setShowThreadScrollUpArrow] = useState(false);
  const [showThreadScrollDownArrow, setShowThreadScrollDownArrow] =
    useState(false);
  const pathname = location.pathname;
  const currentThreadId =
    new URLSearchParams(location.searchStr).get("thread")?.trim() ?? "";
  const isNewThreadActive = isActivePath(pathname, "/chat") && !currentThreadId;
  const isAdminSectionActive = settingsItems.some((item) =>
    isPathInSection(pathname, item.to),
  );
  const homeItem = {
    to: "/",
    label: homeLabel,
    icon: Home,
  };
  const searchItem = {
    to: "/search",
    label: searchLabel,
    icon: Search,
  };
  const threadItems = threads.map((thread) => ({
    to: "/chat",
    label: getThreadLabel(thread.title ?? thread.message, chatLabel),
    fullLabel: (thread.title ?? thread.message) || chatLabel,
    icon: MessageSquareText,
    badge: thread.pseudoId,
    threadId: thread.id,
  }));
  const openThreadMenuItem = openThreadMenu
    ? (threadItems.find((item) => item.threadId === openThreadMenu.threadId) ??
      null)
    : null;

  function handleCreateThread() {
    void navigate({
      to: "/chat",
      search: {
        thread: undefined,
        message: undefined,
        connectors: undefined,
        lexical: undefined,
      },
    });
    onNavigate?.();
  }

  function handleScrollThreadsUp() {
    const container = threadScrollRef.current;
    if (!container) {
      return;
    }

    container.scrollBy({
      top: -Math.max(160, Math.floor(container.clientHeight * 0.75)),
      behavior: "smooth",
    });
  }

  function handleScrollThreadsDown() {
    const container = threadScrollRef.current;
    if (!container) {
      return;
    }

    container.scrollBy({
      top: Math.max(160, Math.floor(container.clientHeight * 0.75)),
      behavior: "smooth",
    });
  }

  useEffect(() => {
    if (!openThreadMenu) {
      return undefined;
    }

    const handleClose = () => {
      setOpenThreadMenu(null);
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenThreadMenu(null);
      }
    };

    window.addEventListener("click", handleClose);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("click", handleClose);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [openThreadMenu]);

  useEffect(() => {
    const container = threadScrollRef.current;
    if (!container) {
      return undefined;
    }

    const updateIndicators = () => {
      const { scrollTop, clientHeight, scrollHeight } = container;
      const remaining = scrollHeight - clientHeight - scrollTop;
      setShowThreadScrollUpArrow(scrollTop > 8);
      setShowThreadScrollDownArrow(remaining > 8);
      if (remaining <= 120 && hasNextPage && !isFetchingNextPage) {
        void fetchNextPage();
      }
    };

    updateIndicators();
    container.addEventListener("scroll", updateIndicators, { passive: true });
    const resizeObserver = new ResizeObserver(() => {
      updateIndicators();
    });
    resizeObserver.observe(container);

    return () => {
      container.removeEventListener("scroll", updateIndicators);
      resizeObserver.disconnect();
    };
  }, [
    threadItems.length,
    expanded,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  ]);

  if (signedOut) {
    return (
      <nav className="flex h-full min-h-0 flex-col overflow-hidden">
        <div className="shrink-0 space-y-1.5">
          <NavItem
            item={homeItem}
            pathname={pathname}
            currentThreadId={currentThreadId}
            expanded={expanded}
            onNavigate={onNavigate}
          />
          <button
            type="button"
            aria-label={sidebarText.oidcSignInLabel}
            title={sidebarText.oidcSignInLabel}
            disabled={signInDisabled}
            className={cn(
              "group flex w-full items-center gap-3 rounded-xl border px-3 py-2 text-left transition-[background-color,border-color,color] duration-150",
              expanded ? "justify-start" : "justify-center",
              signInDisabled
                ? "cursor-not-allowed border-transparent text-muted-foreground/50 opacity-60"
                : "cursor-pointer border-transparent text-muted-foreground hover:border-border/60 hover:bg-secondary/70 hover:text-foreground",
            )}
            onClick={onSignIn}
          >
            <LogIn className="h-4 w-4 shrink-0" />
            <span
              className={cn(
                "min-w-0 flex-1 truncate text-left text-sm font-medium",
                !expanded && "hidden",
              )}
            >
              {sidebarText.oidcSignInLabel}
            </span>
          </button>
        </div>
      </nav>
    );
  }

  return (
    <nav className="flex h-full min-h-0 flex-col overflow-hidden">
      <div className="shrink-0 space-y-1.5">
        <NavItem
          item={homeItem}
          pathname={pathname}
          currentThreadId={currentThreadId}
          expanded={expanded}
          onNavigate={onNavigate}
        />
        <NavItem
          item={searchItem}
          pathname={pathname}
          currentThreadId={currentThreadId}
          expanded={expanded}
          onNavigate={onNavigate}
        />
      </div>

      <section className="mt-6 flex min-h-0 flex-1 flex-col overflow-hidden">
        <div className="shrink-0 space-y-2">
          <div
            className={cn(
              "flex w-full items-center px-2",
              expanded ? "justify-between" : "justify-center",
            )}
          >
            <p className={cn("app-kicker", !expanded && "hidden")}>
              {threadsLabel}
            </p>
          </div>
          <button
            type="button"
            aria-label={newThreadLabel}
            title={newThreadLabel}
            className={cn(
              "group flex w-full cursor-pointer items-center gap-3 rounded-xl border px-3 py-2 transition-[background-color,border-color,color] duration-150",
              expanded ? "justify-start" : "justify-center",
              isNewThreadActive
                ? "border-primary/20 bg-primary/12 text-foreground"
                : "border-transparent text-muted-foreground hover:border-border/60 hover:bg-secondary/70 hover:text-foreground",
            )}
            onClick={handleCreateThread}
          >
            <Plus
              className={cn(
                "h-4 w-4 shrink-0",
                isNewThreadActive && "text-primary",
              )}
            />
            <span
              className={cn(
                "min-w-0 flex-1 truncate text-left text-sm font-medium",
                !expanded && "hidden",
              )}
            >
              {newThreadLabel}
            </span>
          </button>
        </div>
        <div className="relative flex min-h-0 flex-1 mt-1 flex-col overflow-hidden">
          <button
            type="button"
            aria-label={sidebarText.scrollThreadsUpLabel}
            title={sidebarText.scrollThreadsUpLabel}
            className={cn(
              "app-select-shell absolute inset-x-0 top-0.5 z-10 mx-auto h-8 w-8 justify-center rounded-md px-0 transition-opacity duration-200 focus-visible:outline-none focus-within:ring-0",
              showThreadScrollUpArrow
                ? "opacity-100"
                : "pointer-events-none opacity-0",
            )}
            onClick={handleScrollThreadsUp}
          >
            <span className="sr-only">{sidebarText.scrollThreadsUpLabel}</span>
            <ChevronUp className="h-4 w-4 text-muted-foreground" />
          </button>
          <div
            ref={threadScrollRef}
            className="app-scrollbar-hidden min-h-0 flex-1 overflow-y-auto pr-1"
          >
            <div className="space-y-1">
              {threadItems.map((item) => (
                <ThreadNavItem
                  key={item.threadId}
                  item={item}
                  pathname={pathname}
                  currentThreadId={currentThreadId}
                  expanded={expanded}
                  onOpenMenu={(position) => {
                    if (!item.threadId) {
                      return;
                    }
                    setOpenThreadMenu({
                      threadId: item.threadId,
                      x: position.x,
                      y: position.y,
                    });
                  }}
                  actionsLabel={sidebarText.threadActionsLabel}
                  nested
                  onNavigate={onNavigate}
                />
              ))}
            </div>
          </div>
          <button
            type="button"
            aria-label={sidebarText.scrollThreadsDownLabel}
            title={sidebarText.scrollThreadsDownLabel}
            className={cn(
              "app-select-shell absolute inset-x-0 bottom-0.5 z-10 mx-auto h-8 w-8 justify-center rounded-md px-0 transition-opacity duration-200 focus-visible:outline-none focus-within:ring-0",
              showThreadScrollDownArrow
                ? "opacity-100"
                : "pointer-events-none opacity-0",
            )}
            onClick={handleScrollThreadsDown}
          >
            <span className="sr-only">
              {sidebarText.scrollThreadsDownLabel}
            </span>
            <ChevronDown className="h-4 w-4 text-muted-foreground" />
          </button>
        </div>
      </section>

      {userSettingsItem || settingsItems.length > 0 ? (
        <section className="mt-4 shrink-0 space-y-2">
          <div className="space-y-1.5">
            {userSettingsItem ? (
              <NavItem
                item={userSettingsItem}
                pathname={pathname}
                currentThreadId={currentThreadId}
                expanded={expanded}
                onNavigate={onNavigate}
              />
            ) : null}
            {settingsItems.length > 0 && (
              <NavItem
                item={{ to: "/admin", label: adminLabel, icon: ShieldCog }}
                pathname={pathname}
                currentThreadId={currentThreadId}
                expanded={expanded}
                onNavigate={onNavigate}
              />
            )}
          </div>
        </section>
      ) : null}
      <TextInputDialog
        open={renameThreadItem !== null}
        onClose={() => setRenameThreadItem(null)}
        title={sidebarText.renameThreadLabel}
        description={sidebarText.renameThreadDescription}
        label={sidebarText.threadNameLabel}
        initialValue={renameThreadItem?.fullLabel ?? ""}
        placeholder={chatLabel}
        cancelLabel={sidebarText.cancelLabel}
        submitLabel={sidebarText.saveLabel}
        submitBusyLabel={sidebarText.savingLabel}
        onSubmit={async (value) => {
          if (!renameThreadItem) {
            return;
          }

          if (value === renameThreadItem.fullLabel) {
            return;
          }

          await updateChatThread(renameThreadItem.threadId, { title: value });
        }}
      />
      <ConfirmationDialog
        open={deleteThreadItem !== null}
        onClose={() => setDeleteThreadItem(null)}
        title={sidebarText.deleteThreadLabel}
        description={sidebarText.deleteThreadConfirm.replace(
          "{name}",
          deleteThreadItem?.fullLabel ?? chatLabel,
        )}
        cancelLabel={sidebarText.cancelLabel}
        confirmLabel={sidebarText.deleteLabel}
        confirmBusyLabel={sidebarText.deletingLabel}
        onConfirm={async () => {
          if (!deleteThreadItem) {
            return;
          }

          await deleteChatThread(deleteThreadItem.threadId);
          if (currentThreadId === deleteThreadItem.threadId) {
            await navigate({
              to: "/chat",
              search: {
                thread: undefined,
                message: undefined,
                connectors: undefined,
                lexical: undefined,
              },
              replace: true,
            });
          }
        }}
      />
      {openThreadMenu && openThreadMenuItem && typeof document !== "undefined"
        ? createPortal(
            <>
              <div
                className="fixed inset-0 z-119"
                onClick={() => setOpenThreadMenu(null)}
                aria-hidden="true"
              />
              <ThreadActionsMenu
                menuState={openThreadMenu}
                actionsLabel={sidebarText.threadActionsLabel}
                renameLabel={sidebarText.renameThreadLabel}
                deleteLabel={sidebarText.deleteThreadLabel}
                onClose={() => setOpenThreadMenu(null)}
                onRename={() =>
                  setRenameThreadItem({
                    threadId: openThreadMenuItem.threadId!,
                    fullLabel:
                      openThreadMenuItem.fullLabel ?? openThreadMenuItem.label,
                  })
                }
                onDelete={() =>
                  setDeleteThreadItem({
                    threadId: openThreadMenuItem.threadId!,
                    fullLabel:
                      openThreadMenuItem.fullLabel ?? openThreadMenuItem.label,
                  })
                }
              />
            </>,
            document.body,
          )
        : null}
    </nav>
  );
}

export type SidebarSettingsItem = {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
};

export function getSidebarSettingsItems(
  dict: Dictionary,
  isAdmin: boolean,
): SidebarSettingsItem[] {
  if (!isAdmin) {
    return [];
  }

  return getAdminNavigationItems(dict).map(({ to, label, icon }) => ({
    to,
    label,
    icon,
  }));
}

export function getSidebarUserSettingsItem(
  dict: Dictionary,
): SidebarSettingsItem {
  return {
    to: "/settings/integrations",
    label: dict.common.sidebar.settingsLabel,
    icon: Settings,
  };
}

function NavItem({
  item,
  pathname,
  currentThreadId,
  expanded,
  nested = false,
  compact = false,
  onNavigate,
}: {
  item: {
    to: string;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    fullLabel?: string;
    badge?: string;
    threadId?: string;
  };
  pathname: string;
  currentThreadId: string;
  expanded: boolean;
  nested?: boolean;
  compact?: boolean;
  onNavigate?: () => void;
}) {
  const active = item.threadId
    ? isActiveThread(pathname, item.to, currentThreadId, item.threadId)
    : isActivePath(pathname, item.to);

  return (
    <Link
      to={item.to}
      search={
        item.threadId
          ? ({
              thread: item.threadId,
              message: undefined,
              connectors: undefined,
            } as never)
          : undefined
      }
      onClick={onNavigate}
      className={cn(
        "group flex gap-3 rounded-xl border transition-[background-color,border-color,color] duration-150",
        item.badge && expanded ? "items-baseline" : "items-center",
        expanded ? "justify-start" : "justify-center",
        compact ? "px-3 py-1.5" : nested ? "px-3 py-2" : "px-3 py-2.5",
        nested && item.threadId && expanded && "pr-11",
        active
          ? "border-primary/20 bg-primary/12 text-foreground cursor-default"
          : "border-transparent text-muted-foreground hover:border-border/60 hover:bg-secondary/70 hover:text-foreground",
      )}
    >
      {item.badge ? (
        <span
          className={cn(
            "shrink-0 px-1 font-mono text-[13px] font-medium leading-none",
            active ? "text-primary" : "text-muted-foreground",
          )}
        >
          {item.badge}
        </span>
      ) : (
        <item.icon
          className={cn(
            compact ? "h-3.5 w-3.5" : "h-4 w-4",
            "shrink-0",
            active && "text-primary",
          )}
        />
      )}
      <span
        className={cn(
          "min-w-0 flex-1 truncate font-medium",
          compact ? "text-[13px]" : "text-sm",
          !expanded && "hidden",
        )}
      >
        {item.label}
      </span>
    </Link>
  );
}

function ThreadNavItem({
  item,
  pathname,
  currentThreadId,
  expanded,
  nested = false,
  onOpenMenu,
  actionsLabel,
  onNavigate,
}: {
  item: {
    to: string;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    fullLabel?: string;
    badge?: string;
    threadId?: string;
  };
  pathname: string;
  currentThreadId: string;
  expanded: boolean;
  nested?: boolean;
  onOpenMenu: (position: { x: number; y: number }) => void;
  actionsLabel: string;
  onNavigate?: () => void;
}) {
  function handleOpenActions(event: React.MouseEvent<HTMLButtonElement>) {
    event.preventDefault();
    event.stopPropagation();
    onOpenMenu({
      x: event.clientX,
      y: event.clientY,
    });
  }

  return (
    <div
      className="relative"
      onContextMenu={(event) => {
        event.preventDefault();
        event.stopPropagation();
        onOpenMenu({ x: event.clientX, y: event.clientY });
      }}
    >
      <NavItem
        item={item}
        pathname={pathname}
        currentThreadId={currentThreadId}
        expanded={expanded}
        nested={nested}
        onNavigate={onNavigate}
      />
      {expanded && item.threadId ? (
        <button
          type="button"
          aria-label={actionsLabel}
          className="absolute right-2 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-lg border border-transparent text-muted-foreground transition-colors duration-150 hover:border-border/60 hover:bg-secondary/70 hover:text-foreground"
          onClick={handleOpenActions}
        >
          <MoreVertical className="h-4 w-4" />
        </button>
      ) : null}
    </div>
  );
}

function ThreadActionsMenu({
  menuState,
  actionsLabel,
  renameLabel,
  deleteLabel,
  onClose,
  onRename,
  onDelete,
}: {
  menuState: { threadId: string; x: number; y: number };
  actionsLabel: string;
  renameLabel: string;
  deleteLabel: string;
  onClose: () => void;
  onRename: () => void;
  onDelete: () => void;
}) {
  return (
    <OverflowMenuPanel
      ariaLabel={actionsLabel}
      onClose={onClose}
      className="fixed z-120 min-w-40 overflow-hidden border-border/70 bg-card/90 shadow-[0_20px_60px_-24px_rgba(15,23,42,0.6)] backdrop-blur-xl"
      style={{ left: menuState.x, top: menuState.y }}
    >
      <OverflowMenuItem icon={PencilLine} onClick={onRename}>
        {renameLabel}
      </OverflowMenuItem>
      <OverflowMenuItem icon={Trash2} variant="destructive" onClick={onDelete}>
        {deleteLabel}
      </OverflowMenuItem>
    </OverflowMenuPanel>
  );
}

function isActivePath(pathname: string, target: string) {
  return pathname === target || pathname === `${target}/`;
}

function isPathInSection(pathname: string, target: string) {
  return (
    pathname === target ||
    pathname === `${target}/` ||
    pathname.startsWith(`${target}/`)
  );
}

function isActiveThread(
  pathname: string,
  target: string,
  currentThreadId: string,
  targetThreadId: string,
) {
  return isActivePath(pathname, target) && currentThreadId === targetThreadId;
}

function getThreadLabel(message: string, fallbackLabel: string) {
  if (!message) {
    return fallbackLabel;
  }

  return message.length > 28 ? `${message.slice(0, 28).trimEnd()}...` : message;
}
