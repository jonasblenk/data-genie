import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";

export function ConversationState({
  icon: Icon,
  title,
  body,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  body: string;
}) {
  return (
    <Card className="relative overflow-hidden">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-[0.10] dark:opacity-[0.05]"
        style={{
          backgroundImage: "radial-gradient(hsl(var(--foreground)) 1px, transparent 1px)",
          backgroundSize: "20px 20px",
        }}
      />
      <CardContent className="relative flex h-full items-center p-6 sm:p-7" >
        <div className="w-full space-y-5">
          <div className="flex items-start gap-4 sm:gap-5">
            <div className="app-icon-chip h-10 w-10 shrink-0 sm:h-11 sm:w-11">
              <Icon className="h-4 w-4" />
            </div>
            <div className="space-y-2 pt-0.5">
              <h2 className="text-xl font-semibold">{title}</h2>
              <p className="max-w-3xl text-sm leading-7 text-muted-foreground sm:max-w-4xl">
                {body}
              </p>
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}