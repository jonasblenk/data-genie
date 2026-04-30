import { useId } from "react";

import { cn } from "@/lib/utils";
import { FieldLabel } from "@/components/field-label";

export type InputFieldProps = (
  | { value: string | number; onChange: (value: string) => void; defaultValue?: never }
  | { defaultValue: string; value?: never; onChange?: never }
) & {
  /** Label shown above the input */
  label: string;
  /** Optional tooltip shown on the label's help icon */
  hint?: string;
  /** Input type — defaults to "text" */
  type?: "text" | "number" | "email" | "url";
  /** step attribute for type="number" */
  step?: number | string;
  /** Placeholder text */
  placeholder?: string;
  /** Disables the input */
  disabled?: boolean;
  /** Optional form field name */
  name?: string;
  /** html required attribute */
  required?: boolean;
  /** min/max length for text */
  minLength?: number;
  maxLength?: number;
  className?: string;
};

export function InputField({
  label,
  hint,
  value,
  defaultValue,
  onChange,
  type = "text",
  step,
  placeholder,
  disabled = false,
  name,
  required,
  minLength,
  maxLength,
  className,
}: InputFieldProps) {
  const inputId = useId();

  return (
    <div className={cn("space-y-2", className)}>
      <FieldLabel htmlFor={inputId} hint={hint}>
        {label}
      </FieldLabel>
      <input
        id={inputId}
        name={name}
        type={type}
        step={step}
        disabled={disabled}
        required={required}
        minLength={minLength}
        maxLength={maxLength}
        {...(defaultValue !== undefined
          ? { defaultValue }
          : { value, onChange: (e) => onChange?.(e.currentTarget.value) })}
        placeholder={placeholder}
        className="app-input"
      />
    </div>
  );
}
