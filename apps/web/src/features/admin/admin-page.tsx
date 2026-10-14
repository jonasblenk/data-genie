import type { Locale } from "@/lib/i18n";
import { useEffect } from "react";

import { showToast } from "@/components/toast";

import { Button } from "@/components/ui/button";
import { getAdminNavigationItems } from "./admin-navigation";
import { AdminPageProvider } from "./admin-context";
import {
  AdminCreateUserDialog,
  AdminDeleteUserDialog,
} from "./dialogs/admin-user-dialogs";
import { TabButton, getAdminTabHref } from "./admin-ui";
import { useAdminPageModel } from "./hooks/use-admin-page-model";
import { AdminProvidersTab } from "./tabs/admin-providers-tab";
import { AdminStatusTab } from "./tabs/admin-status-tab";
import { AdminUsersTab } from "./tabs/admin-users-tab";
import type { AdminTabId } from "./types";

export type { AdminTabId } from "./types";

export function AdminPage({
  locale,
  activeTab,
}: {
  locale: Locale;
  activeTab: AdminTabId;
}) {
  const { dict, actions, state, flash, adminPageContextValue } =
    useAdminPageModel(locale);
  useEffect(() => {
    if (flash) showToast(flash);
  }, [flash]);
  return (
    <AdminPageProvider value={adminPageContextValue}>
      <div className="flex h-full flex-col">
        <div className="shrink-0">
          <div className="mx-auto w-full max-w-384 px-4 sm:px-6 lg:px-8">
            <div className="flex items-end">
              <div className="min-w-0 flex-1">
                <div className="app-tab-list">
                  {getAdminNavigationItems(dict).map((item) => (
                    <TabButton
                      key={item.id}
                      active={activeTab === item.id}
                      icon={item.icon}
                      label={item.label}
                      to={item.to}
                    />
                  ))}
                </div>
              </div>
              {activeTab === "providers" ? (
                <div className="shrink-0 pb-2">
                  <Button
                    type="submit"
                    form="admin-providers-form"
                    disabled={
                      adminPageContextValue.adminAccessRequired ||
                      state.isSavingProviderRegistry
                    }
                  >
                    {dict.connectorsPage.aiAdmin.saveSettings}
                  </Button>
                </div>
              ) : null}
            </div>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
          <main className="mx-auto w-full max-w-384 px-4 py-4 sm:px-6 lg:px-8">
            <div className="space-y-4">
              {activeTab === "status" ? <AdminStatusTab /> : null}
              {activeTab === "providers" ? (
                <AdminProvidersTab actions={actions} state={state} />
              ) : null}
              {activeTab === "users" ? (
                <AdminUsersTab
                  changingUserId={state.changingUserId}
                  deletingUserId={state.deletingUserId}
                  onOpenCreateDialog={() =>
                    actions.setIsCreateUserDialogOpen(true)
                  }
                  onChangeUserRole={(user, role) =>
                    void actions.handleChangeUserRole(user, role)
                  }
                  onOpenDeleteUser={(user) =>
                    actions.setPendingUserDelete(user)
                  }
                />
              ) : null}
            </div>
            <AdminCreateUserDialog
              open={state.isCreateUserDialogOpen}
              onClose={() => actions.setIsCreateUserDialogOpen(false)}
              isCreatingUser={state.isCreatingUser}
              onSubmit={actions.handleCreateUser}
              onCancel={() => actions.setIsCreateUserDialogOpen(false)}
            />
            <AdminDeleteUserDialog
              open={state.pendingUserDelete !== null}
              onClose={() => actions.setPendingUserDelete(null)}
              pendingUserEmail={state.pendingUserDelete?.email ?? ""}
              onConfirm={async () => {
                if (state.pendingUserDelete)
                  await actions.handleDeleteUser(state.pendingUserDelete);
              }}
            />
          </main>
        </div>
      </div>
    </AdminPageProvider>
  );
}
