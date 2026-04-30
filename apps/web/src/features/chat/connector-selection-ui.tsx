import { AppMultiSelect } from "@/components/app-select";

export function ToolbarMultiSelect({
  name,
  values,
  summaryLabel,
  ariaLabel,
  options,
  specialOptions,
  onChange,
  className,
}: {
  name: string;
  values: string[];
  summaryLabel: string;
  ariaLabel: string;
  options: { value: string; label: string }[];
  specialOptions: {
    id: string;
    label: string;
    active: boolean;
    onSelect: () => void;
  }[];
  onChange: (values: string[]) => void;
  className?: string;
}) {
  return (
    <AppMultiSelect
      name={name}
      values={values}
      summaryLabel={summaryLabel}
      ariaLabel={ariaLabel}
      options={options}
      specialOptions={specialOptions}
      onChange={onChange}
      size="compact"
      className={className}
    />
  );
}

export function ToolbarDivider() {
  return <span className="hidden h-4 w-px bg-border/70 xl:block" aria-hidden="true" />;
}
