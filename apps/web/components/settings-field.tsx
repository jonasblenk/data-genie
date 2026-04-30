import { Eye, EyeOff } from "lucide-react";
import { useId, useState } from "react";

import { parseEnvReference, toEnvReference } from "@data-genie/shared";

import { cn } from "@/lib/utils";
import { FieldLabel } from "@/components/field-label";
import { FloatingTooltip } from "@/components/ui/floating-tooltip";

export type SettingsFieldProps = {
  /** Optional hidden form field name for submitting the raw stored value */
  name?: string;
  /** Label shown above the field */
  label: string;
  /** Optional helper text shown below the label */
  hint?: string;
  /**
   * The current raw stored value. Either a plain string (e.g. "sk-abc123")
   * or an env reference (e.g. "env:OPENAI_API_KEY").
   * The component derives its mode from this value.
   */
  value: string;
  /** Called whenever the value changes in either mode */
  onChange: (value: string) => void;
  /**
   * When true, the input renders as password in database mode with a
   * reveal/hide toggle button.
   */
  secret?: boolean;
  /** Placeholder text for the plain-value input */
  placeholder?: string;
  /**
   * When a secret is already saved server-side, pass the masked display string
   * (e.g. "sk-••••••1234"). Shown as placeholder when value is empty.
   */
  maskedValue?: string | null;
  /** Disables all interaction */
  disabled?: boolean;
  className?: string;
};

type Mode = "database" | "environment";

function ModeButton({
  active,
  disabled,
  onClick,
  tooltip,
  children,
}: {
  active: boolean;
  disabled: boolean;
  onClick: () => void;
  tooltip: string;
  children: React.ReactNode;
}) {
  return (
    <FloatingTooltip content={tooltip}>
      <button
        type="button"
        disabled={disabled}
        onClick={onClick}
        className={cn(
          "rounded-[5px] px-2 py-px transition-colors duration-100",
          active
            ? "bg-background text-foreground shadow-sm"
            : "text-muted-foreground hover:text-foreground",
          disabled && "pointer-events-none opacity-50",
        )}
      >
        {children}
      </button>
    </FloatingTooltip>
  );
}

export function SettingsField({
  name,
  label,
  hint,
  value,
  onChange,
  secret = false,
  placeholder,
  maskedValue,
  disabled = false,
  className,
}: SettingsFieldProps) {
  const inputId = useId();
  const [revealed, setRevealed] = useState(false);

  const mode: Mode = value.toLowerCase().startsWith("env:") ? "environment" : "database";

  // Remember each mode's value so switching back restores what was there before
  const [savedDb, setSavedDb] = useState<string>(mode === "database" ? value : "");
  const [savedEnv, setSavedEnv] = useState<string>(
    mode === "environment" ? (parseEnvReference(value) ?? "") : "",
  );

  const dbValue = mode === "database" ? value : savedDb;
  const envVarName = mode === "environment" ? (parseEnvReference(value) ?? "") : savedEnv;

  function handleModeChange(next: Mode) {
    if (next === mode) return;
    if (next === "environment") {
      setSavedDb(value);
      onChange(savedEnv ? (toEnvReference(savedEnv) ?? "env:") : "env:");
    } else {
      setSavedEnv(parseEnvReference(value) ?? "");
      onChange(savedDb);
    }
  }

  function handleDbChange(raw: string) {
    onChange(raw);
  }

  function handleEnvChange(varName: string) {
    const cleaned = varName.replace(/^env:/i, "").trimStart();
    setSavedEnv(cleaned);
    onChange(toEnvReference(cleaned) ?? "env:");
  }

  const inputType = secret && mode === "database" && !revealed ? "password" : "text";
  const effectivePlaceholder =
    mode === "database" && maskedValue && !dbValue ? maskedValue : (placeholder ?? "");

  return (
    <div className={cn("space-y-2", className)}>
      {name ? <input type="hidden" name={name} value={value} disabled={disabled} /> : null}

      {/* Label row */}
      <div className="inline-flex items-center w-full justify-between gap-3">
        <FieldLabel htmlFor={inputId} hint={hint}>
          {label}
        </FieldLabel>

        {/* Mode toggle */}
        <div
          className="flex items-center rounded-md border border-border/60 bg-muted/40 p-px text-[11px] font-medium leading-none"
          role="group"
          aria-label={`${label} value source`}
        >
          <ModeButton
            active={mode === "database"}
            disabled={disabled}
            onClick={() => handleModeChange("database")}
            tooltip="Stores the value directly in the database"
          >
            Plain
          </ModeButton>
          <ModeButton
            active={mode === "environment"}
            disabled={disabled}
            onClick={() => handleModeChange("environment")}
            tooltip="Reads the value from a server environment variable"
          >
            ENV
          </ModeButton>
        </div>
      </div>

      {/* Input */}
      {mode === "database" ? (
        <div className="relative">
          <input
            id={inputId}
            type={inputType}
            disabled={disabled}
            value={dbValue}
            placeholder={effectivePlaceholder}
            onChange={(e) => handleDbChange(e.currentTarget.value)}
            className={cn("app-input", secret && dbValue && "pr-10")}
          />
          {secret && dbValue ? (
            <button
              type="button"
              disabled={disabled}
              aria-label={revealed ? "Hide value" : "Reveal value"}
              onClick={() => setRevealed((v) => !v)}
              className={cn(
                "absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground transition-colors hover:text-foreground",
                disabled && "pointer-events-none opacity-50",
              )}
            >
              {revealed ? (
                <EyeOff className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Eye className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
          ) : null}
        </div>
      ) : (
        <div className="relative flex items-center">
          {/* Inset env: prefix chip */}
          <span
            aria-hidden="true"
            className="absolute left-0 flex h-full items-center pl-3 font-mono text-xs text-muted-foreground select-none pointer-events-none"
          >
            <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] font-medium tracking-wide text-muted-foreground">
              env:
            </span>
          </span>
          <input
            id={inputId}
            type="text"
            disabled={disabled}
            value={envVarName}
            placeholder="VARIABLE_NAME"
            onChange={(e) => handleEnvChange(e.currentTarget.value)}
            className="app-input pl-17"
            autoCapitalize="characters"
            autoCorrect="off"
            spellCheck={false}
          />
        </div>
      )}

    </div>
  );
}
