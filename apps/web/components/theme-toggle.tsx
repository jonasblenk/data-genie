import { useTheme } from "@/components/theme-provider";

export function ThemeToggle({
  label,
  lightLabel,
  darkLabel,
}: {
  label: string;
  lightLabel: string;
  darkLabel: string;
}) {
  const { resolvedTheme, setTheme } = useTheme();
  const isDark = resolvedTheme === "dark";
  const actionLabel = isDark ? lightLabel : darkLabel;

  return (
    <button
      type="button"
      role="switch"
      aria-checked={isDark}
      data-state={isDark ? "dark" : "light"}
      className="app-select-shell app-theme-toggle h-8 w-14 shrink-0 rounded-md px-0 focus-visible:outline-none focus-within:ring-0"
      onClick={() => setTheme(isDark ? "light" : "dark")}
      aria-label={label}
      title={actionLabel}
    >
      <span className="sr-only">{actionLabel}</span>
      <span className="app-theme-toggle__scene" aria-hidden="true">
        <span className="app-theme-toggle__orb" />
        <span className="app-theme-toggle__cloud app-theme-toggle__cloud--1" />
        <span className="app-theme-toggle__cloud app-theme-toggle__cloud--2" />
        <span className="app-theme-toggle__cloud app-theme-toggle__cloud--3" />
        <span className="app-theme-toggle__cloud app-theme-toggle__cloud--4" />
        <span className="app-theme-toggle__star app-theme-toggle__star--1" />
        <span className="app-theme-toggle__star app-theme-toggle__star--2" />
        <span className="app-theme-toggle__star app-theme-toggle__star--3" />
        <span className="app-theme-toggle__star app-theme-toggle__star--4" />
      </span>
    </button>
  );
}
