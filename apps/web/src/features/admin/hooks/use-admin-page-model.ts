import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuthCredentialsVersion } from "@/lib/auth";
import {
  getEnabledDevAuthActorProfile,
  useDevAuthActorId,
} from "@/lib/dev-auth";
import { getDictionary, type Locale } from "@/lib/i18n";
import { getApiBaseUrl } from "@/lib/api";
import { buildEmptyLlmProviderRegistry } from "../utils/admin-defaults";
import {
  adminDashboardQueryKey,
  adminDashboardQueryOptions,
} from "./admin-dashboard-query";
import { useAdminAiSettings } from "./use-admin-ai-settings";
import { useAdminUsers } from "./use-admin-users";
export type ActionMessages = {
  errorBody: string;
  errorTitle: string;
  successBody: string;
  successTitle: string;
};
export type FlashState = {
  title: string;
  body: string;
  tone: "success" | "error";
};
export function useAdminPageModel(locale: Locale) {
  const queryClient = useQueryClient();
  const devAuthActorId = useDevAuthActorId();
  const authCredentialsVersion = useAuthCredentialsVersion();
  const devAuthActor = getEnabledDevAuthActorProfile(devAuthActorId);
  const dict = getDictionary(locale);
  const [flash, setFlash] = useState<FlashState | null>(null);
  const query = useQuery(
    adminDashboardQueryOptions({ authCredentialsVersion, devAuthActorId }),
  );
  const data = query.data ?? {
    apiBaseUrl: getApiBaseUrl(),
    apiOnline: false,
    authDenied: false,
    llmProviderRegistry: buildEmptyLlmProviderRegistry(),
    users: [],
  };
  const adminAccessRequired = devAuthActor
    ? !devAuthActor.isAdmin
    : query.isPending || data.authDenied;
  async function runAdminAction<T>({
    action,
    messages,
    onSuccess,
  }: {
    action: () => Promise<T>;
    messages: ActionMessages;
    onSuccess?: (result: T) => void;
  }) {
    if (adminAccessRequired) return false;
    setFlash(null);
    try {
      const result = await action();
      onSuccess?.(result);
      setFlash({
        title: messages.successTitle,
        body: messages.successBody,
        tone: "success",
      });
      void queryClient.invalidateQueries({ queryKey: adminDashboardQueryKey });
      return true;
    } catch {
      setFlash({
        title: messages.errorTitle,
        body: messages.errorBody,
        tone: "error",
      });
      return false;
    }
  }
  const aiSettings = useAdminAiSettings(
    dict,
    adminAccessRequired,
    runAdminAction,
    data,
    setFlash,
  );
  const users = useAdminUsers(dict, runAdminAction);
  return {
    dict,
    flash,
    adminPageContextValue: { adminAccessRequired, data, dict, locale },
    actions: {
      ...aiSettings,
      ...users,
      closeDiscoveredProviderModelsDialog: () =>
        aiSettings.setDiscoveredProviderModelsDialog(null),
    },
    state: { ...aiSettings.state, ...users.state, ...aiSettings, ...users },
  };
}
