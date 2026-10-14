import { createContext, useContext, type ReactNode } from "react";

import type { AdminDashboardData } from "@/lib/api";
import type { Dictionary, Locale } from "@/lib/i18n";

type AdminPageContextValue = {
  adminAccessRequired: boolean;
  data: AdminDashboardData;
  dict: Dictionary;
  locale: Locale;
};

const AdminPageContext = createContext<AdminPageContextValue | null>(null);

export function AdminPageProvider({
  children,
  value,
}: {
  children: ReactNode;
  value: AdminPageContextValue;
}) {
  return (
    <AdminPageContext.Provider value={value}>
      {children}
    </AdminPageContext.Provider>
  );
}

export function useAdminPageContext() {
  const value = useContext(AdminPageContext);

  if (value === null) {
    throw new Error(
      "useAdminPageContext must be used within an AdminPageProvider",
    );
  }

  return value;
}
