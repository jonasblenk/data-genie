import { Button } from "@/components/ui/button";
import { Toast } from "../admin-ui";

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

export function PluginOauthCard({
  title,
  body,
  buttonLabel,
  disabled,
  oauthErrorMessage,
  oauthErrorTitle,
  onConnect,
}: {
  title: string;
  body: string;
  buttonLabel: string;
  disabled: boolean;
  oauthErrorMessage: string | null;
  oauthErrorTitle: string;
  onConnect: () => void;
}) {
  return (
    <div className="space-y-3 rounded-xl border border-border/60 bg-background/50 p-4">
      <div>
        <p className="text-sm font-semibold text-foreground">{title}</p>
        <p className="mt-1.5 text-sm leading-6 text-muted-foreground">{body}</p>
      </div>
      {oauthErrorMessage ? (
        <Toast title={oauthErrorTitle} body={oauthErrorMessage} tone="error" />
      ) : null}
      <Button type="button" variant="outline" disabled={disabled} onClick={onConnect}>
        {buttonLabel}
      </Button>
    </div>
  );
}
