import type { AdminTabId } from "./types";

import { AdminPage } from "./admin-page";
import { AdminNoAccessPage } from "./admin-no-access-page";
import { getEnabledDevAuthActorProfile, useDevAuthActorId } from "@/lib/dev-auth";
import { useCurrentLocale } from "@/lib/i18n";

export function AdminTabRoute({ activeTab }: { activeTab: AdminTabId }) {
  const locale = useCurrentLocale();
  const devAuthActorId = useDevAuthActorId();
  const devAuthActor = getEnabledDevAuthActorProfile(devAuthActorId);

  if (devAuthActor && !devAuthActor.isAdmin) {
    return <AdminNoAccessPage locale={locale} />;
  }

  return <AdminPage locale={locale} activeTab={activeTab} />;
}
