import { AppSelect } from "@/components/app-select";
import { FieldLabel } from "@/components/field-label";

import { useAdminPageContext } from "../admin-context";
import type { EditableProviderRegistryDraft } from "./admin-ai-settings-utils";
import {
  getDefaultModelOptions,
  getProviderRegistrySelectionOptions,
  setDefaultProviderModel,
} from "./admin-ai-settings-utils";

export function AdminProviderRegistryCard({
  draft,
  disabled,
  onDraftChange,
}: {
  draft: EditableProviderRegistryDraft;
  disabled: boolean;
  onDraftChange: (next: EditableProviderRegistryDraft) => void;
}) {
  const { dict, locale } = useAdminPageContext();
  const defaultModelOptions = getDefaultModelOptions(draft);

  return (
    <section className="app-shell-card">
      <div className="border-b border-border/60 px-5 py-4">
        <h3 className="text-sm font-semibold text-foreground">
          {dict.connectorsPage.aiAdmin.providersTitle}
        </h3>
      </div>
      <div className="grid gap-5 p-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-2">
            <FieldLabel
              hint={dict.connectorsPage.aiAdmin.userModelSelectionHint}
            >
              {dict.connectorsPage.aiAdmin.userModelSelection}
            </FieldLabel>
            <AppSelect
              name="userModelSelection"
              ariaLabel={dict.connectorsPage.aiAdmin.userModelSelection}
              value={
                draft.user_model_selection_enabled ? "enabled" : "disabled"
              }
              options={getProviderRegistrySelectionOptions(dict)}
              disabled={disabled}
              onChange={(value) =>
                onDraftChange({
                  ...draft,
                  user_model_selection_enabled: value === "enabled",
                })
              }
            />
          </label>

          <label className="block space-y-2">
            <FieldLabel hint={dict.connectorsPage.aiAdmin.defaultModelHint}>
              {dict.connectorsPage.aiAdmin.defaultModel}
            </FieldLabel>
            <AppSelect
              name="defaultModelKey"
              ariaLabel={dict.connectorsPage.aiAdmin.defaultModel}
              value={draft.default_model_key ?? ""}
              options={defaultModelOptions}
              placeholder={dict.connectorsPage.aiAdmin.defaultModelEmpty}
              disabled={disabled}
              onChange={(value) =>
                onDraftChange(setDefaultProviderModel(draft, value || null))
              }
            />
          </label>
        </div>
      </div>
    </section>
  );
}
