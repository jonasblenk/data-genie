import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { ChevronDown, Plus, Search, Shield, User } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { AdminUserRecord, AdminUserRole } from "@/lib/api";
import { cn } from "@/lib/utils";

import { useAdminPageContext } from "../admin-context";
import { formatDateTime } from "../utils/date-time";
import { formatIdentityProvider } from "../utils/admin-format";

// ─── Avatar ───────────────────────────────────────────────────────────────────

function UserAvatar({
  name,
  imageUrl,
}: {
  name: string;
  imageUrl?: string | null;
}) {
  const initials = name
    .split(" ")
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");

  // Deterministic color from name
  const hue =
    (name.split("").reduce((acc, c) => acc + c.charCodeAt(0), 0) * 37) % 360;

  if (imageUrl) {
    return (
      <img
        src={imageUrl}
        alt={name}
        className="h-9 w-9 shrink-0 rounded-full object-cover"
        onError={(e) => {
          e.currentTarget.style.display = "none";
          e.currentTarget.nextElementSibling?.removeAttribute("hidden");
        }}
      />
    );
  }

  return (
    <div
      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-semibold text-white"
      style={{ background: `hsl(${hue} 55% 52%)` }}
      aria-hidden="true"
    >
      {initials || "?"}
    </div>
  );
}

// ─── Role Change Popover ─────────────────────────────────────────────────────

function RoleChangeButton({
  user,
  disabled,
  onChange,
  dict,
}: {
  user: AdminUserRecord;
  disabled: boolean;
  onChange: (role: AdminUserRole) => void;
  dict: ReturnType<typeof import("@/lib/i18n").getDictionary>;
}) {
  const [open, setOpen] = useState(false);
  const [pendingRole, setPendingRole] = useState<AdminUserRole | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [panelStyle, setPanelStyle] = useState<{
    top: number;
    left: number;
  } | null>(null);

  function handleClose() {
    setOpen(false);
    setPendingRole(null);
  }

  function handleConfirm() {
    if (pendingRole) onChange(pendingRole);
    handleClose();
  }

  useLayoutEffect(() => {
    if (!open) return;

    function updatePosition() {
      const trigger = ref.current?.getBoundingClientRect();
      if (!trigger) return;
      setPanelStyle({ top: trigger.bottom + 4, left: trigger.left });
    }

    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative inline-block">
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          setOpen((v) => !v);
          setPendingRole(null);
        }}
        className={cn(
          "flex items-center gap-1.5 rounded-full py-0.5 pl-2 pr-1.5 text-[11px] font-semibold transition-colors",
          "hover:opacity-80",
          user.role === "admin"
            ? "bg-primary/12 text-primary dark:bg-primary/20"
            : "bg-muted text-muted-foreground",
          disabled && "pointer-events-none opacity-60",
        )}
        aria-haspopup="true"
        aria-expanded={open}
      >
        {user.role === "admin" ? (
          <Shield className="h-2.5 w-2.5" />
        ) : (
          <User className="h-2.5 w-2.5" />
        )}
        {user.role}
        <ChevronDown className="h-3 w-3 opacity-60" />
      </button>

      {open && (
        <>
          <div
            className="fixed inset-0 z-90"
            onClick={handleClose}
            aria-hidden="true"
          />
          {createPortal(
            <div
              ref={panelRef}
              className="min-w-44 origin-top-left rounded-xl border border-border bg-card p-1 shadow-lg"
              style={
                panelStyle
                  ? {
                      position: "fixed",
                      top: panelStyle.top,
                      left: panelStyle.left,
                      zIndex: 100,
                    }
                  : { position: "fixed", visibility: "hidden" }
              }
            >
              <p className="px-3 py-1.5 text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
                Change role
              </p>
              {(["member", "admin"] as AdminUserRole[]).map((role) => (
                <button
                  key={role}
                  type="button"
                  className={cn(
                    "flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm transition-colors hover:bg-muted",
                    (pendingRole === role ||
                      (pendingRole === null && user.role === role)) &&
                      "font-semibold text-foreground",
                    pendingRole === role && "bg-muted",
                  )}
                  onClick={() => {
                    if (user.role !== role) setPendingRole(role);
                  }}
                >
                  {role === "admin" ? (
                    <Shield className="h-3.5 w-3.5 text-primary" />
                  ) : (
                    <User className="h-3.5 w-3.5 text-muted-foreground" />
                  )}
                  <span className="capitalize">{role}</span>
                  {user.role === role && pendingRole === null && (
                    <span className="ml-auto text-[10px] text-muted-foreground">
                      Current
                    </span>
                  )}
                  {pendingRole === role && (
                    <span className="ml-auto text-[10px] text-primary">
                      Selected
                    </span>
                  )}
                </button>
              ))}
              {pendingRole !== null && (
                <div className="mt-1 flex gap-1.5 border-t border-border/60 px-2 py-2">
                  <button
                    type="button"
                    onClick={handleConfirm}
                    className="flex-1 rounded-lg bg-primary px-2 py-1.5 text-[11px] font-semibold text-primary-foreground transition-colors hover:opacity-90"
                  >
                    Confirm
                  </button>
                  <button
                    type="button"
                    onClick={handleClose}
                    className="flex-1 rounded-lg border border-border px-2 py-1.5 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-muted"
                  >
                    Cancel
                  </button>
                </div>
              )}
            </div>,
            document.body,
          )}
        </>
      )}
    </div>
  );
}

// ─── User row ─────────────────────────────────────────────────────────────────

function UserRow({
  user,
  adminAccessRequired,
  changingUserId,
  deletingUserId,
  onChangeUserRole,
  onOpenDeleteUser,
  dict,
  locale,
}: {
  user: AdminUserRecord;
  adminAccessRequired: boolean;
  changingUserId: string | null;
  deletingUserId: string | null;
  onChangeUserRole: (user: AdminUserRecord, role: AdminUserRole) => void;
  onOpenDeleteUser: (user: AdminUserRecord) => void;
  dict: ReturnType<typeof import("@/lib/i18n").getDictionary>;
  locale: import("@/lib/i18n").Locale;
}) {
  const isChanging = changingUserId === user.id;
  const isDeleting = deletingUserId === user.id;

  return (
    <div className="flex items-center gap-3 border-b border-border/60 px-4 py-3 last:border-0">
      <UserAvatar name={user.display_name} imageUrl={user.profile_image_url} />

      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-foreground">
            {user.display_name}
          </span>
          <RoleChangeButton
            user={user}
            disabled={adminAccessRequired || isChanging}
            onChange={(role) => onChangeUserRole(user, role)}
            dict={dict}
          />
        </div>
        <div className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
          <span>{user.email}</span>
          <span className="hidden sm:inline">
            {formatIdentityProvider(
              user.identity_provider,
              dict.connectorsPage.users.providers,
            )}
          </span>
          {user.last_login_at ? (
            <span>Last seen {formatDateTime(user.last_login_at, locale)}</span>
          ) : (
            <span className="italic">
              {dict.connectorsPage.users.neverLoggedIn}
            </span>
          )}
        </div>
      </div>

      <Button
        type="button"
        variant="outline"
        disabled={adminAccessRequired || isDeleting}
        onClick={() => onOpenDeleteUser(user)}
        className="shrink-0 text-xs"
      >
        {isDeleting
          ? dict.connectorsPage.flash.userDeletingLabel
          : dict.connectorsPage.actions.deleteUser}
      </Button>
    </div>
  );
}

// ─── Filter pill types ────────────────────────────────────────────────────────

type UserFilter = "all" | "admins" | "members" | "never_logged_in";

// ─── Main Tab ─────────────────────────────────────────────────────────────────

export function AdminUsersTab({
  changingUserId,
  deletingUserId,
  onOpenCreateDialog,
  onChangeUserRole,
  onOpenDeleteUser,
}: {
  changingUserId: string | null;
  deletingUserId: string | null;
  onOpenCreateDialog: () => void;
  onChangeUserRole: (user: AdminUserRecord, role: AdminUserRole) => void;
  onOpenDeleteUser: (user: AdminUserRecord) => void;
}) {
  const { adminAccessRequired, data, dict, locale } = useAdminPageContext();
  const [userSearch, setUserSearch] = useState("");
  const [filter, setFilter] = useState<UserFilter>("all");

  const adminCount = data.users.filter((u) => u.role === "admin").length;

  const filteredUsers = useMemo(() => {
    let users = data.users;

    if (filter === "admins") users = users.filter((u) => u.role === "admin");
    else if (filter === "members")
      users = users.filter((u) => u.role === "member");
    else if (filter === "never_logged_in")
      users = users.filter((u) => !u.last_login_at);

    const query = userSearch.trim().toLowerCase();
    if (query) {
      users = users.filter((u) =>
        [u.display_name, u.email, u.role, u.identity_provider]
          .join(" ")
          .toLowerCase()
          .includes(query),
      );
    }

    return users;
  }, [data.users, userSearch, filter]);

  const filterOptions: { value: UserFilter; label: string }[] = [
    {
      value: "all",
      label: `${dict.connectorsPage.users.filters.all} (${data.users.length})`,
    },
    {
      value: "admins",
      label: `${dict.connectorsPage.users.filters.admins} (${adminCount})`,
    },
    {
      value: "members",
      label: `${dict.connectorsPage.users.filters.members} (${data.users.length - adminCount})`,
    },
    {
      value: "never_logged_in",
      label: dict.connectorsPage.users.filters.never_logged_in,
    },
  ];

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="app-kicker">{dict.connectorsPage.users.badge}</p>
          <h2 className="mt-1 text-xl font-semibold text-foreground">
            {dict.connectorsPage.users.title}
          </h2>
        </div>
        <Button
          type="button"
          disabled={adminAccessRequired}
          onClick={onOpenCreateDialog}
        >
          <Plus className="mr-2 h-4 w-4" />
          {dict.connectorsPage.actions.createUser}
        </Button>
      </div>

      {/* Filter + Search bar */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1 rounded-xl p-1">
          {filterOptions.map((opt) => (
            <button
              key={opt.value}
              type="button"
              onClick={() => setFilter(opt.value)}
              className={cn(
                "rounded-lg border border-transparent px-3 py-1.5 text-sm font-medium transition-colors",
                filter === opt.value
                  ? "border-primary/20 bg-primary/12 text-primary"
                  : "text-muted-foreground hover:bg-secondary/80 hover:text-foreground",
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="relative ml-auto">
          <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <input
            type="search"
            value={userSearch}
            onChange={(e) => setUserSearch(e.currentTarget.value)}
            placeholder={dict.connectorsPage.users.searchPlaceholder}
            className="app-input h-9 pl-8 text-xs"
          />
        </div>
      </div>

      {/* User list */}
      <div className="app-shell-card overflow-hidden">
        {data.authDenied ? (
          <div className="px-5 py-5 text-sm text-muted-foreground">
            {dict.connectorsPage.accessDeniedBody}
          </div>
        ) : filteredUsers.length === 0 ? (
          <div className="px-5 py-8 text-center text-sm text-muted-foreground">
            {data.users.length === 0
              ? dict.connectorsPage.users.emptyState
              : dict.connectorsPage.users.emptySearchState}
          </div>
        ) : (
          <div>
            {filteredUsers.map((user) => (
              <UserRow
                key={user.id}
                user={user}
                adminAccessRequired={adminAccessRequired}
                changingUserId={changingUserId}
                deletingUserId={deletingUserId}
                onChangeUserRole={onChangeUserRole}
                onOpenDeleteUser={onOpenDeleteUser}
                dict={dict}
                locale={locale}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
