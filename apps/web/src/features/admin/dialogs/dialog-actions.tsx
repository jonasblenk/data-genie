import { Button } from "@/components/ui/button";

export function DialogActions({
  cancelLabel,
  confirmLabel,
  confirmBusyLabel,
  disabled = false,
  formId,
  onCancel,
}: {
  cancelLabel: string;
  confirmLabel: string;
  confirmBusyLabel?: string;
  disabled?: boolean;
  formId?: string;
  onCancel: () => void;
}) {
  return (
    <div className="flex justify-end gap-2">
      <Button type="button" variant="outline" onClick={onCancel}>
        {cancelLabel}
      </Button>
      <Button type="submit" form={formId} disabled={disabled}>
        {disabled && confirmBusyLabel ? confirmBusyLabel : confirmLabel}
      </Button>
    </div>
  );
}
