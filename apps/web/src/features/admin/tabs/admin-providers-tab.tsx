
import { AdminDiscoveredProviderModelsDialog } from "../dialogs/admin-discovered-provider-models-dialog";
import { useAdminPageContext } from "../admin-context";
import { AdminProviderAccordion } from "./admin-provider-accordion";
import { AdminProviderRegistryCard } from "./admin-provider-registry-card";
import type { EditableProviderRegistryDraft } from "./admin-ai-settings-utils";

type ProviderActions = {
  handleDiscoverProviderModels: (
    providerId: EditableProviderRegistryDraft["providers"][number]["provider_id"],
  ) => Promise<void>;
  handleImportDiscoveredProviderModels: (selectedKeys: string[]) => void;
  handleSaveProviderRegistry: (event: React.FormEvent<HTMLFormElement>) => Promise<void>;
  closeDiscoveredProviderModelsDialog: () => void;
  setProviderRegistryDraft: React.Dispatch<React.SetStateAction<EditableProviderRegistryDraft>>;
};

type ProviderState = {
  discoveredProviderModelsDialog: React.ComponentProps<typeof AdminDiscoveredProviderModelsDialog>["state"];
  discoveringProviderId: string | null;
  isSavingProviderRegistry: boolean;
  providerRegistryDraft: EditableProviderRegistryDraft;
};

export function AdminProvidersTab({
  actions,
  state,
}: {
  actions: ProviderActions;
  state: ProviderState;
}) {
  const { adminAccessRequired } = useAdminPageContext();
  return (
    <form id="admin-providers-form" className="grid gap-6" onSubmit={(event) => void actions.handleSaveProviderRegistry(event)}>

      {/* Global registry settings */}
      <AdminProviderRegistryCard
        draft={state.providerRegistryDraft}
        disabled={adminAccessRequired || state.isSavingProviderRegistry}
        onDraftChange={(next) => actions.setProviderRegistryDraft(next)}
      />

      {/* Provider cards */}
      <AdminProviderAccordion
        draft={state.providerRegistryDraft}
        discoveringProviderId={state.discoveringProviderId}
        disabled={adminAccessRequired || state.isSavingProviderRegistry}
        onDiscoverProvider={(providerId) => void actions.handleDiscoverProviderModels(providerId)}
        onDraftChange={(next) => actions.setProviderRegistryDraft(next)}
      />

      <AdminDiscoveredProviderModelsDialog
        open={state.discoveredProviderModelsDialog !== null}
        state={state.discoveredProviderModelsDialog}
        onClose={actions.closeDiscoveredProviderModelsDialog}
        onImport={actions.handleImportDiscoveredProviderModels}
      />
    </form>
  );
}
