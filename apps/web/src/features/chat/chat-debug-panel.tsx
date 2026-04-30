import { ChevronDown, X } from "lucide-react";
import { createPortal } from "react-dom";
import { useEffect, useState } from "react";

import type { ChatLlmDebugRecord, ChatToolCallRecord } from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";

export function ChatDebugChip({
  label,
  debugData,
  expanded,
  onClick,
}: {
  label: string;
  debugData: ChatLlmDebugRecord;
  expanded: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-expanded={expanded}
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 font-mono text-[11px] uppercase tracking-[0.18em] transition-colors ${
        expanded
          ? "border-border/60 bg-primary/10 text-foreground hover:border-primary/40 hover:bg-primary/12"
          : "border-border/60 bg-background/70 text-muted-foreground hover:border-primary/40 hover:text-foreground"
      }`}
    >
      <span>{label}</span>
      {typeof debugData.roundTripCount === "number" ? <span>{debugData.roundTripCount}</span> : null}
    </button>
  );
}

export function ChatDebugPanel({
  isOpen,
  onClose,
  debugData,
  toolCalls,
  dictionary,
}: {
  isOpen: boolean;
  onClose: () => void;
  debugData: ChatLlmDebugRecord;
  toolCalls: ChatToolCallRecord[];
  dictionary: Dictionary;
}) {
  const t = dictionary.chatPage.debugMeta;
  const rounds = debugData.rounds ?? [];
  const debugToolCalls = Array.isArray(debugData.toolCalls) ? debugData.toolCalls : [];
  const searchToolCalls = toolCalls.filter((tc) => (tc.searchResults ?? []).length > 0);
  const hasPrompts = Boolean(debugData.developerPrompt || debugData.userPrompt);
  const hasTools = debugToolCalls.length > 0 || searchToolCalls.length > 0;
  const hasTimings =
    (debugData.stepTimingsMs && Object.keys(debugData.stepTimingsMs).length > 0) ||
    (debugData.stepBreakdowns && Object.keys(debugData.stepBreakdowns).length > 0);

  const tabs: { id: DebugTab; label: string }[] = [
    ...(rounds.length > 0 ? [{ id: "trace" as DebugTab, label: t.tabTrace }] : []),
    ...(hasPrompts ? [{ id: "prompts" as DebugTab, label: t.tabPrompts }] : []),
    ...(hasTools ? [{ id: "tools" as DebugTab, label: t.tabTools }] : []),
    ...(hasTimings ? [{ id: "timings" as DebugTab, label: t.tabTimings }] : []),
  ];

  const [activeTab, setActiveTab] = useState<DebugTab>(() => tabs[0]?.id ?? "trace");

  useEffect(() => {
    if (isOpen && tabs.length > 0) setActiveTab(tabs[0].id);
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const handler = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [isOpen, onClose]);

  useEffect(() => {
    if (typeof document === "undefined") return;
    document.body.style.overflow = isOpen ? "hidden" : "";
    return () => { document.body.style.overflow = ""; };
  }, [isOpen]);

  if (!isOpen || typeof document === "undefined") return null;

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-end justify-center sm:items-center p-0 sm:p-4"
      role="presentation"
      onClick={onClose}
    >
      <div className="absolute inset-0 bg-background/60 backdrop-blur-sm" aria-hidden="true" />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t.dialogTitle}
        className="relative z-10 flex h-[92dvh] sm:h-[85vh] w-full sm:max-w-4xl flex-col overflow-hidden rounded-t-2xl sm:rounded-2xl border border-border/60 bg-background shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* header */}
        <div className="flex shrink-0 items-center justify-between gap-4 border-b border-border/50 px-4 py-3 sm:px-5">
          <div className="flex items-center gap-3 min-w-0">
            <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
              {t.dialogTitle}
            </span>
            {typeof debugData.roundTripCount === "number" ? (
              <span className="rounded border border-border/50 bg-muted/40 px-2 py-0.5 font-mono text-[10px] tabular-nums text-muted-foreground">
                {debugData.roundTripCount} {t.roundTrips.toLowerCase()}
              </span>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="shrink-0 rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* tab bar */}
        {tabs.length > 1 ? (
          <div className="flex shrink-0 items-center border-b border-border/50 px-4 sm:px-5 overflow-x-auto">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`relative shrink-0 px-4 py-2.5 font-mono text-[11px] uppercase tracking-[0.16em] transition-colors whitespace-nowrap ${
                  activeTab === tab.id
                    ? "text-foreground after:absolute after:bottom-0 after:left-0 after:right-0 after:h-px after:bg-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        ) : null}

        {/* tab content */}
        <div className="min-h-0 flex-1 overflow-y-auto">
          {activeTab === "trace" && rounds.length > 0 ? (
            <DebugTraceTab rounds={rounds} t={t} />
          ) : activeTab === "prompts" && hasPrompts ? (
            <DebugPromptsTab debugData={debugData} t={t} />
          ) : activeTab === "tools" && hasTools ? (
            <DebugToolsTab debugToolCalls={debugToolCalls} searchToolCalls={searchToolCalls} t={t} />
          ) : activeTab === "timings" && hasTimings ? (
            <DebugTimingsTab debugData={debugData} t={t} />
          ) : null}
        </div>
      </div>
    </div>,
    document.body,
  );
}

type DebugTab = "trace" | "prompts" | "tools" | "timings";

// ─────────────────────────────────────────────────────────────────────────────
// Tab: Trace
// ─────────────────────────────────────────────────────────────────────────────

function DebugTraceTab({
  rounds,
  t,
}: {
  rounds: NonNullable<ChatLlmDebugRecord["rounds"]>;
  t: Dictionary["chatPage"]["debugMeta"];
}) {
  return (
    <div className="p-4 sm:p-5">
      <div className="relative">
        {rounds.length > 1 ? (
          <div className="absolute left-2.5 top-5 bottom-5 w-px bg-border/40" aria-hidden="true" />
        ) : null}
        {rounds.map((round) => {
          const isFinal = round.toolCallsRequested.length === 0;
          return (
            <div key={round.round} className="relative flex gap-3 mb-3">
              <div
                className={`relative z-10 mt-4.25 h-2 w-2 shrink-0 rounded-full border-2 ${
                  isFinal ? "border-primary bg-primary/40" : "border-border/80 bg-background"
                }`}
              />
              <div
                className={`flex-1 overflow-hidden rounded-xl border ${
                  isFinal ? "border-primary/25 bg-primary/5" : "border-border/50 bg-muted/10"
                }`}
              >
                <div className="flex flex-wrap items-center gap-2 border-b border-border/30 px-3 py-2">
                  <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
                    {t.llmRoundLabel} {round.round}
                  </span>
                  <DebugBadge accent={isFinal}>{isFinal ? t.finalAnswer : t.toolCall}</DebugBadge>
                  {round.toolCallsRequested.length > 0 ? (
                    <span className="ml-1 font-mono text-[10px] text-muted-foreground/60">
                      {round.toolCallsRequested.length} call{round.toolCallsRequested.length !== 1 ? "s" : ""}
                    </span>
                  ) : null}
                </div>
                <div className="divide-y divide-border/25">
                  {round.toolCallsRequested.length > 0 ? (
                    <div className="px-3 py-2.5 space-y-1.5">
                      <DebugSectionLabel>{t.llmToServer}</DebugSectionLabel>
                      <div className="flex flex-wrap gap-1.5">
                        {round.toolCallsRequested.map((name) => (
                          <code
                            key={name}
                            className="inline-block rounded border border-border/50 bg-muted/30 px-2 py-0.5 font-mono text-[11px] text-foreground"
                          >
                            {name}
                          </code>
                        ))}
                      </div>
                    </div>
                  ) : null}
                  {round.toolResponses && round.toolResponses.length > 0 ? (
                    <div className="px-3 py-2.5 space-y-1.5">
                      <DebugSectionLabel>{t.serverToLlm}</DebugSectionLabel>
                      <div className="space-y-1.5">
                        {round.toolResponses.map((resp, i) => (
                          <ExpandableRawBlock
                            key={`${resp.toolCallId ?? ""}-${i}`}
                            content={resp.content}
                            expandLabel={t.expand}
                            collapseLabel={t.collapse}
                          />
                        ))}
                      </div>
                    </div>
                  ) : null}
                  {round.content ? (
                    <div className="px-3 py-2.5 space-y-1.5">
                      <DebugSectionLabel>{isFinal ? t.finalAnswer : t.llmOutput}</DebugSectionLabel>
                      <ExpandableRawBlock
                        content={round.content}
                        expandLabel={t.expand}
                        collapseLabel={t.collapse}
                      />
                    </div>
                  ) : null}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Tab: Prompts
// ─────────────────────────────────────────────────────────────────────────────

function DebugPromptsTab({
  debugData,
  t,
}: {
  debugData: ChatLlmDebugRecord;
  t: Dictionary["chatPage"]["debugMeta"];
}) {
  return (
    <div className="p-4 sm:p-5 space-y-5">
      {debugData.developerPrompt ? (
        <ExpandablePromptSection
          label={t.developerPrompt}
          prompt={debugData.developerPrompt}
          expandLabel={t.expand}
          collapseLabel={t.collapse}
          defaultExpanded
        />
      ) : null}
      {debugData.userPrompt ? (
        <ExpandablePromptSection
          label={t.userPrompt}
          prompt={debugData.userPrompt}
          expandLabel={t.expand}
          collapseLabel={t.collapse}
          defaultExpanded
        />
      ) : null}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Tab: Tools
// ─────────────────────────────────────────────────────────────────────────────

function DebugToolsTab({
  debugToolCalls,
  searchToolCalls,
  t,
}: {
  debugToolCalls: Array<Record<string, unknown>>;
  searchToolCalls: ChatToolCallRecord[];
  t: Dictionary["chatPage"]["debugMeta"];
}) {
  return (
    <div className="p-4 sm:p-5 space-y-5">
      {searchToolCalls.length > 0 ? (
        <section className="space-y-2">
          <DebugSectionHeading>{t.searchResults}</DebugSectionHeading>
          <div className="space-y-2">
            {searchToolCalls.map((toolCall, index) => {
              const query =
                typeof toolCall.arguments.query === "string" ? toolCall.arguments.query.trim() : "";
              return (
                <ExpandableSection
                  key={toolCall.id ?? `${toolCall.toolName}-${index}`}
                  summary={query || toolCall.toolName}
                  badge={
                    (toolCall.searchResults ?? []).length > 0
                      ? String((toolCall.searchResults ?? []).length)
                      : undefined
                  }
                  defaultExpanded={index === 0}
                >
                  {toolCall.resultSummary ? (
                    <p className="mb-2 text-[12px] text-muted-foreground">{toolCall.resultSummary}</p>
                  ) : null}
                  <div className="space-y-1.5">
                    {(toolCall.searchResults ?? []).map((result, ri) => (
                      <div
                        key={`${toolCall.id ?? toolCall.toolName}-${ri}`}
                        className="rounded-lg border border-border/40 bg-background/60 px-3 py-2"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="min-w-0 flex-1">
                            {result.sourceUrl ? (
                              <a
                                href={result.sourceUrl}
                                target="_blank"
                                rel="noreferrer"
                                className="app-link wrap-break-word text-sm font-medium"
                              >
                                {result.title}
                              </a>
                            ) : (
                              <p className="wrap-break-word text-sm font-medium text-foreground">{result.title}</p>
                            )}
                            {result.documentId ? (
                              <p className="mt-0.5 font-mono text-[10px] text-muted-foreground">
                                {t.document}: {result.documentId}
                              </p>
                            ) : null}
                          </div>
                          {typeof result.score === "number" ? (
                            <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                              {t.score}: {result.score}
                            </span>
                          ) : null}
                        </div>
                      </div>
                    ))}
                  </div>
                </ExpandableSection>
              );
            })}
          </div>
        </section>
      ) : null}
      {debugToolCalls.length > 0 ? (
        <section className="space-y-2">
          <DebugSectionHeading>{t.toolCalls}</DebugSectionHeading>
          <div className="space-y-2">
            {debugToolCalls.map((toolCall, index) => {
              const title =
                typeof toolCall.tool_name === "string" ? toolCall.tool_name : `tool-call-${index + 1}`;
              const serializedArguments = formatDebugJson(toolCall.arguments);
              const serializedResult = formatDebugJson(toolCall.result);
              const meta = renderDebugToolCallMeta(toolCall, t);
              const hasError = typeof toolCall.error === "string" && toolCall.error.trim().length > 0;
              return (
                <ExpandableSection
                  key={typeof toolCall.id === "string" ? toolCall.id : `${title}-${index}`}
                  summary={title}
                  badge={typeof toolCall.status === "string" ? toolCall.status : undefined}
                  badgeError={hasError}
                  defaultExpanded={index === 0}
                >
                  {meta.length > 0 ? (
                    <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
                      {meta.map(([label, value]) => (
                        <div key={label}>
                          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
                            {label}
                          </p>
                          <p className="mt-0.5 text-[12px] font-medium text-foreground">{value}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  {serializedArguments ? (
                    <div className="mb-2">
                      <p className="mb-1 font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
                        {t.arguments}
                      </p>
                      <pre className="rounded-lg border border-border/40 bg-muted/20 p-3 font-mono text-[11px] leading-5 whitespace-pre-wrap wrap-break-word text-foreground">
                        {serializedArguments}
                      </pre>
                    </div>
                  ) : null}
                  {serializedResult ? (
                    <div>
                      <p className="mb-1 font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
                        {t.result}
                      </p>
                      <ExpandableRawBlock
                        content={serializedResult}
                        expandLabel={t.expand}
                        collapseLabel={t.collapse}
                      />
                    </div>
                  ) : null}
                </ExpandableSection>
              );
            })}
          </div>
        </section>
      ) : null}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Tab: Timings
// ─────────────────────────────────────────────────────────────────────────────

function DebugTimingsTab({
  debugData,
  t,
}: {
  debugData: ChatLlmDebugRecord;
  t: Dictionary["chatPage"]["debugMeta"];
}) {
  return (
    <div className="p-4 sm:p-5 space-y-5">
      {debugData.stepTimingsMs && Object.keys(debugData.stepTimingsMs).length > 0 ? (
        <section className="space-y-2">
          <DebugSectionHeading>{t.stepTimings}</DebugSectionHeading>
          <div className="grid gap-2 sm:grid-cols-3">
            {Object.entries(debugData.stepTimingsMs).map(([step, durationMs]) => (
              <div key={step} className="rounded-xl border border-border/50 bg-muted/10 px-4 py-3">
                <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
                  {resolveStepLabel(step, t)}
                </p>
                <p className="mt-1.5 text-base font-semibold tabular-nums text-foreground">
                  {formatDurationMs(durationMs)}
                </p>
              </div>
            ))}
          </div>
        </section>
      ) : null}
      {debugData.stepBreakdowns && Object.keys(debugData.stepBreakdowns).length > 0 ? (
        <section className="space-y-3">
          <DebugSectionHeading>{t.stepBreakdowns}</DebugSectionHeading>
          {Object.entries(debugData.stepBreakdowns).map(([phase, entries]) => (
            <div key={phase} className="space-y-2">
              <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-muted-foreground">
                {resolveStepLabel(phase, t)}
              </p>
              {entries.map((entry, index) => (
                <div
                  key={`${phase}-${index}`}
                  className="rounded-xl border border-border/50 bg-muted/10 px-4 py-3"
                >
                  <p className="text-sm font-medium text-foreground">{formatBreakdownTitle(entry)}</p>
                  <div className="mt-3 grid gap-2 sm:grid-cols-3">
                    {renderTimingItems(entry).map(([label, value]) => (
                      <div key={label}>
                        <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
                          {label}
                        </p>
                        <p className="mt-0.5 text-[12px] font-medium text-foreground">{value}</p>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ))}
        </section>
      ) : null}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Shared small components
// ─────────────────────────────────────────────────────────────────────────────

function DebugSectionHeading({ children }: { children: React.ReactNode }) {
  return (
    <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">{children}</p>
  );
}

function DebugSectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground/70">{children}</p>
  );
}

function DebugBadge({ children, accent = false }: { children: React.ReactNode; accent?: boolean }) {
  return (
    <span
      className={`rounded px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em] ${
        accent ? "bg-primary/15 text-primary" : "bg-muted/60 text-muted-foreground"
      }`}
    >
      {children}
    </span>
  );
}

function ExpandableSection({
  summary,
  badge,
  badgeError = false,
  defaultExpanded = false,
  children,
}: {
  summary: string;
  badge?: string;
  badgeError?: boolean;
  defaultExpanded?: boolean;
  children: React.ReactNode;
}) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  return (
    <div className="overflow-hidden rounded-xl border border-border/50 bg-background/60">
      <button
        type="button"
        onClick={() => setExpanded((c) => !c)}
        aria-expanded={expanded}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-left hover:bg-muted/20 transition-colors"
      >
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 text-muted-foreground/60 transition-transform ${expanded ? "rotate-180" : ""}`}
          aria-hidden="true"
        />
        <span className="flex-1 truncate text-sm font-medium text-foreground">{summary}</span>
        {badge ? (
          <span
            className={`shrink-0 rounded border px-1.5 py-0.5 font-mono text-[10px] ${
              badgeError
                ? "border-destructive/40 bg-destructive/10 text-destructive"
                : "border-border/50 bg-muted/30 text-muted-foreground"
            }`}
          >
            {badge}
          </span>
        ) : null}
      </button>
      {expanded ? <div className="border-t border-border/30 p-4">{children}</div> : null}
    </div>
  );
}

function resolveStepLabel(step: string, t: Dictionary["chatPage"]["debugMeta"]) {
  switch (step) {
    case "planning":
      return t.planning;
    case "seed_search":
      return t.seedSearch;
    case "followup_search":
      return t.followupSearch;
    case "live_read":
      return t.liveRead;
    case "generation":
      return t.generation;
    case "total":
      return t.total;
    default:
      return step;
  }
}

function formatDurationMs(durationMs: number) {
  if (durationMs >= 1000) {
    return `${(durationMs / 1000).toFixed(2)}s`;
  }
  return `${durationMs} ms`;
}

function formatExactTimestamp(value: unknown) {
  return typeof value === "string" ? value : undefined;
}

function formatDebugJson(value: unknown) {
  if (!value || typeof value !== "object") {
    return undefined;
  }

  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function renderDebugToolCallMeta(
  toolCall: Record<string, unknown>,
  t: Dictionary["chatPage"]["debugMeta"],
): Array<[string, string]> {
  const items: Array<[string, string]> = [];
  if (typeof toolCall.phase === "string") {
    items.push([t.phase, toolCall.phase]);
  }
  if (typeof toolCall.status === "string") {
    items.push([t.status, toolCall.status]);
  }
  const startedAt = formatExactTimestamp(toolCall.started_at);
  if (startedAt) {
    items.push([t.startedAt, startedAt]);
  }
  const completedAt = formatExactTimestamp(toolCall.completed_at);
  if (completedAt) {
    items.push([t.completedAt, completedAt]);
  }
  if (typeof toolCall.duration_ms === "number") {
    items.push([t.duration, formatDurationMs(toolCall.duration_ms)]);
  }
  if (typeof toolCall.error === "string" && toolCall.error.trim()) {
    items.push([t.error, toolCall.error]);
  }
  return items;
}

function formatBreakdownTitle(entry: Record<string, unknown>) {
  const connectorTypes = Array.isArray(entry.connector_types)
    ? entry.connector_types.filter((item): item is string => typeof item === "string")
    : [];
  const mode = entry.mode === "batched" ? "batched" : "single";
  if (connectorTypes.length === 0) {
    return mode;
  }
  return `${connectorTypes.join(" + ")} (${mode})`;
}

function renderTimingItems(entry: Record<string, unknown>): Array<[string, string]> {
  const timings = entry.timings_ms && typeof entry.timings_ms === "object"
    ? entry.timings_ms as Record<string, unknown>
    : {};
  const counts = entry.candidate_counts && typeof entry.candidate_counts === "object"
    ? entry.candidate_counts as Record<string, unknown>
    : {};
  const results = entry.result_counts && typeof entry.result_counts === "object"
    ? entry.result_counts as Record<string, unknown>
    : {};

  const items: Array<[string, string]> = [];
  const orderedTimingKeys: Array<[string, string]> = [
    ["embedding", "Embedding"],
    ["vector_query", "Vector query"],
    ["lexical_query", "Lexical query"],
    ["merge_rank", "Merge/rank"],
    ["total", "Total"],
  ];
  for (const [key, label] of orderedTimingKeys) {
    const value = timings[key];
    if (typeof value === "number") {
      items.push([label, formatDurationMs(value)]);
    }
  }
  const orderedCountKeys: Array<[string, string]> = [
    ["vector", "Vector candidates"],
    ["lexical", "Lexical candidates"],
    ["merged", "Merged candidates"],
    ["hits", "Returned hits"],
  ];
  for (const [key, label] of orderedCountKeys) {
    const value = counts[key];
    if (typeof value === "number") {
      items.push([label, String(value)]);
    }
  }
  if (Object.keys(results).length > 0) {
    const rendered = Object.entries(results)
      .filter((entry): entry is [string, number] => typeof entry[1] === "number")
      .map(([connectorType, count]) => `${connectorType}: ${count}`)
      .join(", ");
    if (rendered) {
      items.push(["Result counts", rendered]);
    }
  }
  return items;
}

function ExpandableRawBlock({
  content,
  expandLabel,
  collapseLabel,
}: {
  content: string;
  expandLabel: string;
  collapseLabel: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const lines = content.split("\n");
  const previewLines = 4;
  const canExpand = lines.length > previewLines;
  const visibleContent = !expanded && canExpand ? lines.slice(0, previewLines).join("\n") + "\n…" : content;

  return (
    <div className="rounded-lg border border-border/40 bg-muted/20">
      <div className="flex items-center justify-between gap-2 px-3 py-1.5">
        <span className="font-mono text-[10px] text-muted-foreground/60 tabular-nums">
          {lines.length} {lines.length === 1 ? "line" : "lines"}
        </span>
        {canExpand ? (
          <button
            type="button"
            onClick={() => setExpanded((c) => !c)}
            aria-expanded={expanded}
            className="flex items-center gap-1 font-mono text-[10px] uppercase tracking-[0.14em] text-primary transition-colors hover:text-primary/80"
          >
            {expanded ? collapseLabel : expandLabel}
            <ChevronDown
              className={`h-3 w-3 transition-transform ${expanded ? "rotate-180" : ""}`}
              aria-hidden="true"
            />
          </button>
        ) : null}
      </div>
      <pre className="overflow-x-auto px-3 pb-3 font-mono text-[11px] leading-5 text-foreground whitespace-pre-wrap wrap-break-word">
        {visibleContent}
      </pre>
    </div>
  );
}

function ExpandablePromptSection({
  label,
  prompt,
  expandLabel,
  collapseLabel,
  defaultExpanded = false,
}: {
  label: string;
  prompt: string;
  expandLabel: string;
  collapseLabel: string;
  defaultExpanded?: boolean;
}) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const lines = prompt.split("\n");

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-3">
        <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">{label}</p>
        <div className="flex items-center gap-2">
          <span className="font-mono text-[10px] text-muted-foreground/50 tabular-nums">
            {lines.length} lines
          </span>
          <button
            type="button"
            onClick={() => setExpanded((current) => !current)}
            aria-expanded={expanded}
            className="flex items-center gap-1 font-mono text-[10px] uppercase tracking-[0.14em] text-primary transition-colors hover:text-primary/80"
          >
            {expanded ? collapseLabel : expandLabel}
            <ChevronDown
              className={`h-3 w-3 transition-transform ${expanded ? "rotate-180" : ""}`}
              aria-hidden="true"
            />
          </button>
        </div>
      </div>
      <pre
        className={`overflow-x-auto rounded-xl border border-border/50 bg-muted/15 px-4 py-3 font-mono text-[11px] leading-6 whitespace-pre-wrap wrap-break-word text-foreground ${
          expanded ? "" : "max-h-32 overflow-y-hidden"
        }`}
      >
        {prompt}
      </pre>
    </div>
  );
}

