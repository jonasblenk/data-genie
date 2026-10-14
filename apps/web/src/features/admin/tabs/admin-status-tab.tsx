import { useAdminPageContext } from "../admin-context";
export function AdminStatusTab() {
  const { data, dict } = useAdminPageContext();
  return (
    <section className="app-shell-card p-5">
      <h2 className="text-sm font-semibold">
        {dict.connectorsPage.tabs.status}
      </h2>
      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <div className="app-metric-tile">
          <p className="app-kicker">API</p>
          <p className="mt-2 text-sm">
            {data.apiOnline
              ? dict.connectorsPage.chatApiOnline
              : dict.connectorsPage.chatApiOffline}
          </p>
        </div>
        <div className="app-metric-tile">
          <p className="app-kicker">{dict.connectorsPage.tabs.providers}</p>
          <p className="mt-2 text-sm">
            {
              data.llmProviderRegistry.providers.filter(
                (provider) => provider.enabled,
              ).length
            }
          </p>
        </div>
      </div>
    </section>
  );
}
