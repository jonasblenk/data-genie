import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { createAdminUser, deleteAdminUser, updateAdminUserRole, type AdminUserRecord, type AdminUserRole } from "@/lib/api";
import type { getDictionary } from "@/lib/i18n";
import type { ActionMessages } from "./use-admin-page-model";

export function useAdminUsers(
  dict: ReturnType<typeof getDictionary>,
  runAdminAction: <T>(params: {
    action: () => Promise<T>;
    messages: ActionMessages;
    onSuccess?: (result: T) => void;
  }) => Promise<boolean>,
) {
  const [isCreateUserDialogOpen, setIsCreateUserDialogOpen] = useState(false);
  const [pendingUserDelete, setPendingUserDelete] = useState<AdminUserRecord | null>(null);

  const createUserMutation = useMutation({
    mutationFn: ({ email, displayName, role }: { email: string; displayName: string; role: AdminUserRole }) =>
      createAdminUser({ email, displayName, role }),
  });
  const updateUserRoleMutation = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: AdminUserRole }) => updateAdminUserRole({ userId, role }),
  });
  const deleteUserMutation = useMutation({
    mutationFn: (userId: string) => deleteAdminUser(userId),
  });

  async function handleCreateUser(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const form = event.currentTarget;
    const formData = new FormData(form);
    const email = String(formData.get("email") ?? "").trim();
    const displayName = String(formData.get("displayName") ?? "").trim();
    const role = String(formData.get("role") ?? "member") as AdminUserRole;

    await runAdminAction({
      action: () => createUserMutation.mutateAsync({ email, displayName, role }),
      onSuccess: () => {
        form.reset();
        setIsCreateUserDialogOpen(false);
      },
      messages: {
        successTitle: dict.connectorsPage.flash.userCreatedTitle,
        successBody: dict.connectorsPage.flash.userCreatedBody,
        errorTitle: dict.connectorsPage.flash.userCreateErrorTitle,
        errorBody: dict.connectorsPage.flash.userCreateErrorBody,
      },
    });
  }

  async function handleChangeUserRole(user: AdminUserRecord, role: AdminUserRole) {
    if (role === user.role) {
      return;
    }

    await runAdminAction({
      action: () => updateUserRoleMutation.mutateAsync({ userId: user.id, role }),
      messages: {
        successTitle: dict.connectorsPage.flash.userUpdatedTitle,
        successBody: dict.connectorsPage.flash.userUpdatedBody,
        errorTitle: dict.connectorsPage.flash.userUpdateErrorTitle,
        errorBody: dict.connectorsPage.flash.userUpdateErrorBody,
      },
    });
  }

  async function handleDeleteUser(user: AdminUserRecord) {
    await runAdminAction({
      action: () => deleteUserMutation.mutateAsync(user.id),
      messages: {
        successTitle: dict.connectorsPage.flash.userDeletedTitle,
        successBody: dict.connectorsPage.flash.userDeletedBody,
        errorTitle: dict.connectorsPage.flash.userDeleteErrorTitle,
        errorBody: dict.connectorsPage.flash.userDeleteErrorBody,
      },
    });
  }

  return {
    handleChangeUserRole,
    handleCreateUser,
    handleDeleteUser,
    isCreateUserDialogOpen,
    pendingUserDelete,
    setIsCreateUserDialogOpen,
    setPendingUserDelete,
    state: {
      changingUserId: updateUserRoleMutation.isPending ? updateUserRoleMutation.variables?.userId ?? null : null,
      deletingUserId: deleteUserMutation.isPending ? deleteUserMutation.variables ?? null : null,
      isCreatingUser: createUserMutation.isPending,
    },
  };
}
