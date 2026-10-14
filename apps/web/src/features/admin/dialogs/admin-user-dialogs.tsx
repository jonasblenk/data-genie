import { useId } from "react";

import { AppSelect } from "@/components/app-select";
import { ConfirmationDialog, DialogShell } from "@/components/ui/dialog";
import { useAdminPageContext } from "../admin-context";
import { EmptyStateCard } from "../admin-ui";
import { DialogActions } from "./dialog-actions";

export function AdminCreateUserDialog({
  open,
  onClose,
  isCreatingUser,
  onSubmit,
  onCancel,
}: {
  open: boolean;
  onClose: () => void;
  isCreatingUser: boolean;
  onSubmit: (event: React.FormEvent<HTMLFormElement>) => void;
  onCancel: () => void;
}) {
  const { adminAccessRequired, dict } = useAdminPageContext();
  const formId = useId();

  return (
    <DialogShell
      open={open}
      onClose={onClose}
      title={dict.connectorsPage.users.createTitle}
      description={dict.connectorsPage.users.createDescription}
      footer={
        adminAccessRequired ? null : (
          <DialogActions
            cancelLabel={dict.connectorsPage.actions.cancel}
            confirmLabel={dict.connectorsPage.actions.createUser}
            confirmBusyLabel={`${dict.connectorsPage.actions.createUser}...`}
            disabled={isCreatingUser}
            formId={formId}
            onCancel={onCancel}
          />
        )
      }
    >
      {adminAccessRequired ? (
        <EmptyStateCard body={dict.connectorsPage.adminOnlyBody} compact />
      ) : (
        <form id={formId} className="grid gap-4" onSubmit={onSubmit}>
          <div className="grid gap-4 md:grid-cols-2">
            <label className="block space-y-2">
              <span className="app-kicker">
                {dict.connectorsPage.users.form.displayName}
              </span>
              <input
                type="text"
                name="displayName"
                required
                minLength={1}
                maxLength={255}
                disabled={isCreatingUser}
                placeholder={
                  dict.connectorsPage.users.form.displayNamePlaceholder
                }
                className="app-input"
              />
            </label>
            <label className="block space-y-2">
              <span className="app-kicker">
                {dict.connectorsPage.users.form.email}
              </span>
              <input
                type="email"
                name="email"
                required
                minLength={3}
                maxLength={320}
                disabled={isCreatingUser}
                placeholder={dict.connectorsPage.users.form.emailPlaceholder}
                className="app-input"
              />
            </label>
          </div>
          <label className="block space-y-2">
            <span className="app-kicker">
              {dict.connectorsPage.users.form.role}
            </span>
            <AppSelect
              name="role"
              value="member"
              ariaLabel={dict.connectorsPage.users.form.role}
              options={[
                {
                  value: "member",
                  label: dict.connectorsPage.users.roles.member,
                },
                {
                  value: "admin",
                  label: dict.connectorsPage.users.roles.admin,
                },
              ]}
            />
          </label>
          <p className="text-sm leading-6 text-muted-foreground">
            {dict.connectorsPage.users.form.helper}
          </p>
        </form>
      )}
    </DialogShell>
  );
}

export function AdminDeleteUserDialog({
  open,
  onClose,
  pendingUserEmail,
  onConfirm,
}: {
  open: boolean;
  onClose: () => void;
  pendingUserEmail: string;
  onConfirm: () => Promise<void>;
}) {
  const { dict } = useAdminPageContext();

  return (
    <ConfirmationDialog
      open={open}
      onClose={onClose}
      title={dict.connectorsPage.actions.deleteUser}
      description={dict.connectorsPage.users.deleteConfirm.replace(
        "{email}",
        pendingUserEmail,
      )}
      cancelLabel={dict.connectorsPage.actions.cancel}
      confirmLabel={dict.connectorsPage.actions.deleteUser}
      confirmBusyLabel={dict.connectorsPage.flash.userDeletingLabel}
      onConfirm={onConfirm}
    />
  );
}
