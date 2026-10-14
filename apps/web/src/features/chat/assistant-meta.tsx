import { ChevronDown } from "lucide-react";
import { useEffect, useState } from "react";

import {
  CompactCitationList,
  scrollCompactCitationItemIntoView,
  type CompactCitationListItem,
} from "@/components/compact-citation-list";
import { Card, CardContent } from "@/components/ui/card";
import type {
  ChatCitationRecord,
  ChatLlmDebugRecord,
  ChatToolCallRecord,
} from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";

import { ChatDebugChip, ChatDebugPanel } from "./chat-debug-panel";

export function AssistantMeta({
  messageId,
  citations,
  toolCalls,
  debugData,
  data,
  dictionary,
  onOpenLatestPanel,
}: {
  messageId: string;
  citations: ChatCitationRecord[];
  toolCalls: ChatToolCallRecord[];
  debugData?: ChatLlmDebugRecord;
  data?: {
    generationProvider: string | null;
    generationModel: string | null;
    generationUsage: { total_tokens?: number } | null;
    responseDurationSeconds: number | null;
  };
  dictionary: Dictionary;
  onOpenLatestPanel?: () => void;
}) {
  const chatCopy = dictionary.chatPage;
  const [openPanel, setOpenPanel] = useState<AssistantDetailPanel>(null);
  const [pendingCitationNumber, setPendingCitationNumber] = useState<
    number | null
  >(null);
  const [highlightedSourceItemId, setHighlightedSourceItemId] = useState<
    string | null
  >(null);
  const { items: sourceItems, citationTargetIds } = buildSourceItems({
    citations,
    toolCalls,
    dictionary,
    t: chatCopy,
    messageId,
  });
  const hasDetails =
    Boolean(data?.generationProvider) ||
    Boolean(data?.generationModel) ||
    typeof data?.generationUsage?.total_tokens === "number";
  const hasMeta =
    sourceItems.length > 0 ||
    toolCalls.length > 0 ||
    Boolean(debugData) ||
    typeof data?.responseDurationSeconds === "number" ||
    hasDetails;

  const togglePanel = (panel: Exclude<AssistantDetailPanel, null>) => {
    setOpenPanel((current) => (current === panel ? null : panel));
  };

  useEffect(() => {
    if (typeof window === "undefined") {
      return undefined;
    }

    const handleCitationActivate = (event: Event) => {
      const detail = (
        event as CustomEvent<{ messageId: string; referenceNumber: number }>
      ).detail;
      if (!detail || detail.messageId !== messageId) {
        return;
      }

      setPendingCitationNumber(detail.referenceNumber);
      setOpenPanel("sources");
    };

    window.addEventListener(
      "chat-citation-reference-activate",
      handleCitationActivate as EventListener,
    );
    return () => {
      window.removeEventListener(
        "chat-citation-reference-activate",
        handleCitationActivate as EventListener,
      );
    };
  }, [messageId]);

  useEffect(() => {
    if (typeof window === "undefined" || !openPanel) {
      return;
    }

    const frameId = window.requestAnimationFrame(() => {
      onOpenLatestPanel?.();
    });

    return () => {
      window.cancelAnimationFrame(frameId);
    };
  }, [onOpenLatestPanel, openPanel]);

  useEffect(() => {
    if (
      openPanel !== "sources" ||
      pendingCitationNumber === null ||
      typeof document === "undefined"
    ) {
      return;
    }

    const sourceItemId = citationTargetIds[pendingCitationNumber - 1] ?? null;
    const citation = document.getElementById(
      `chat-citation-${messageId}-${pendingCitationNumber}`,
    );

    setHighlightedSourceItemId(sourceItemId);
    scrollCompactCitationItemIntoView(citation, onOpenLatestPanel);
    setPendingCitationNumber(null);

    return () => {
      // The shared citation scroll helper uses requestAnimationFrame and does not expose a handle.
    };
  }, [
    citationTargetIds,
    messageId,
    onOpenLatestPanel,
    openPanel,
    pendingCitationNumber,
  ]);

  useEffect(() => {
    if (!highlightedSourceItemId || typeof window === "undefined") {
      return;
    }

    const timerId = window.setTimeout(() => {
      setHighlightedSourceItemId(null);
    }, 2200);

    return () => {
      window.clearTimeout(timerId);
    };
  }, [highlightedSourceItemId]);

  if (!hasMeta) {
    return null;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <MetaChipButton
          label={chatCopy.metrics.sources}
          value={String(sourceItems.length)}
          expanded={openPanel === "sources"}
          onClick={() => togglePanel("sources")}
        />
        {toolCalls.length > 0 ? (
          <MetaChipButton
            label={chatCopy.metrics.tools}
            value={String(toolCalls.length)}
            expanded={openPanel === "tools"}
            onClick={() => togglePanel("tools")}
          />
        ) : null}
        {hasDetails ? (
          <MetaChipButton
            label={chatCopy.metrics.details}
            expanded={openPanel === "details"}
            onClick={() => togglePanel("details")}
          />
        ) : null}
        {debugData ? (
          <ChatDebugChip
            label={chatCopy.metrics.debug}
            debugData={debugData}
            expanded={openPanel === "debug"}
            onClick={() => togglePanel("debug")}
          />
        ) : null}
        {typeof data?.responseDurationSeconds === "number" ? (
          <MetaChip
            label={chatCopy.metrics.duration}
            value={formatDurationChip(data.responseDurationSeconds)}
          />
        ) : null}
      </div>
      <div>
        {openPanel === "sources" ? (
          <CompactCitationList
            items={sourceItems}
            emptyTitle={chatCopy.noCitationsTitle}
            emptyBody={chatCopy.noCitationsBody}
            collapsible={false}
            highlightedItemId={highlightedSourceItemId}
          />
        ) : openPanel === "tools" && toolCalls.length > 0 ? (
          <ToolCallsPanel
            toolCalls={toolCalls}
            dictionary={dictionary}
            t={chatCopy}
          />
        ) : openPanel === "details" && hasDetails ? (
          <AssistantDetailsPanel data={data} t={chatCopy} />
        ) : null}
      </div>
      {debugData ? (
        <ChatDebugPanel
          isOpen={openPanel === "debug"}
          onClose={() => setOpenPanel(null)}
          debugData={debugData}
          toolCalls={toolCalls}
          dictionary={dictionary}
        />
      ) : null}
    </div>
  );
}

function buildSourceItems({
  citations,
  toolCalls,
  dictionary,
  t,
  messageId,
}: {
  citations: ChatCitationRecord[];
  toolCalls: ChatToolCallRecord[];
  dictionary: Dictionary;
  t: Dictionary["chatPage"];
  messageId: string;
}) {
  const citedItems = new Map<string, CompactCitationListItem>();
  const supplementalItems = new Map<string, CompactCitationListItem>();
  const citationTargetIds: string[] = [];

  citations.forEach((citation, index) => {
    const key = resolveSourceItemKey({
      connectorType: citation.connector_type,
      documentId: citation.document_id,
      sourceUrl: citation.source_url,
      title: citation.title,
      fallback: citation.chunk_id ?? `citation-${index + 1}`,
    });
    const existing = citedItems.get(key);
    const source =
      citation.connector_type === "web"
        ? t.citationMeta.web
        : (citation.plugin_label ??
          dictionary.connectorTypes[
            citation.connector_type as keyof Dictionary["connectorTypes"]
          ] ??
          citation.connector_type);

    citationTargetIds[index] = key;
    if (!existing) {
      citedItems.set(key, {
        id: key,
        title: citation.title,
        secondaryText: citation.path ?? undefined,
        source,
        sourceUrl: citation.source_url,
        snippet: citation.snippet,
        anchorId: `chat-citation-${messageId}-${index + 1}`,
        details: citation.path
          ? [{ label: t.citationMeta.path, value: citation.path }]
          : undefined,
        badges:
          typeof citation.score === "number"
            ? [{ label: t.citationMeta.score, value: citation.score }]
            : undefined,
      });
      return;
    }

    if (!existing.sourceUrl && citation.source_url) {
      existing.sourceUrl = citation.source_url;
    }
    if (!existing.snippet && citation.snippet) {
      existing.snippet = citation.snippet;
    }
    if (!existing.anchorId) {
      existing.anchorId = `chat-citation-${messageId}-${index + 1}`;
    }
    if ((!existing.details || existing.details.length === 0) && citation.path) {
      existing.details = [{ label: t.citationMeta.path, value: citation.path }];
    }
    if (!existing.secondaryText && citation.path) {
      existing.secondaryText = citation.path;
    }

    const currentScoreBadge = existing.badges?.find(
      (badge) => badge.label === t.citationMeta.score,
    );
    if (
      typeof citation.score === "number" &&
      (!currentScoreBadge ||
        Number(citation.score) >
          Number(currentScoreBadge.value ?? Number.NEGATIVE_INFINITY))
    ) {
      existing.badges = [
        ...(existing.badges ?? []).filter(
          (badge) => badge.label !== t.citationMeta.score,
        ),
        { label: t.citationMeta.score, value: citation.score },
      ];
    }
  });

  toolCalls.forEach((toolCall, index) => {
    if (toolCall.phase !== "live_read" || toolCall.status !== "completed") {
      return;
    }

    const key = resolveSourceItemKey({
      connectorType: toolCall.connectorType,
      documentId: toolCall.documentId,
      sourceUrl: toolCall.sourceUrl,
      title: toolCall.title ?? t.toolCallFallbackTitle,
      fallback: `${toolCall.toolName}:${index}`,
    });

    const existingCited = citedItems.get(key);
    const source =
      toolCall.pluginLabel ??
      dictionary.connectorTypes[
        toolCall.connectorType as keyof Dictionary["connectorTypes"]
      ] ??
      toolCall.connectorType;
    const title = toolCall.title ?? t.toolCallFallbackTitle;

    if (existingCited) {
      if (!existingCited.sourceUrl && toolCall.sourceUrl) {
        existingCited.sourceUrl = toolCall.sourceUrl;
      }
      if (!existingCited.snippet && toolCall.resultSummary) {
        existingCited.snippet = toolCall.resultSummary;
      }
      return;
    }

    const existingSupplemental = supplementalItems.get(key);
    if (!existingSupplemental) {
      supplementalItems.set(key, {
        id: key,
        title,
        source,
        sourceUrl: toolCall.sourceUrl,
        snippet: toolCall.resultSummary,
      });
      return;
    }

    if (!existingSupplemental.sourceUrl && toolCall.sourceUrl) {
      existingSupplemental.sourceUrl = toolCall.sourceUrl;
    }
    if (!existingSupplemental.snippet && toolCall.resultSummary) {
      existingSupplemental.snippet = toolCall.resultSummary;
    }
  });

  return {
    items: [...citedItems.values(), ...supplementalItems.values()],
    citationTargetIds,
  };
}

type AssistantDetailPanel = "sources" | "tools" | "details" | "debug" | null;

function resolveSourceItemKey({
  connectorType,
  documentId,
  sourceUrl,
  title,
  fallback,
}: {
  connectorType: string;
  documentId?: string | null;
  sourceUrl?: string | null;
  title: string;
  fallback: string;
}) {
  const normalizedSourceUrl = sourceUrl?.trim();
  if (normalizedSourceUrl) {
    return normalizedSourceUrl;
  }

  const normalizedDocumentId = documentId?.trim();
  if (normalizedDocumentId) {
    return `${connectorType}:${normalizedDocumentId}`;
  }

  return `${connectorType}:${title.trim().toLowerCase()}:${fallback}`;
}

function MetaChip({ label, value }: { label: string; value?: string }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-border/60 bg-background/70 px-3 py-1 font-mono text-[11px] text-muted-foreground">
      <span className="uppercase tracking-[0.18em]">{label}</span>
      {value ? <span>{value}</span> : null}
    </span>
  );
}

function MetaChipButton({
  label,
  value,
  expanded,
  onClick,
}: {
  label: string;
  value?: string;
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
      {value ? <span>{value}</span> : null}
      <ChevronDown
        className={`h-3.5 w-3.5 transition-transform ${expanded ? "rotate-180" : ""}`}
      />
    </button>
  );
}

function AssistantDetailsPanel({
  data,
  t,
}: {
  data?: {
    generationProvider: string | null;
    generationModel: string | null;
    generationUsage: { total_tokens?: number } | null;
  };
  t: Dictionary["chatPage"];
}) {
  const items: Array<{ label: string; value: string }> = [];
  if (data?.generationProvider) {
    items.push({ label: t.metrics.provider, value: data.generationProvider });
  }
  if (data?.generationModel) {
    items.push({ label: t.metrics.model, value: data.generationModel });
  }
  if (typeof data?.generationUsage?.total_tokens === "number") {
    items.push({
      label: t.metrics.tokens,
      value: String(data.generationUsage.total_tokens),
    });
  }

  if (items.length === 0) {
    return null;
  }

  return (
    <Card>
      <CardContent className="grid gap-3 sm:grid-cols-3 p-4 sm:p-4">
        {items.map((item) => (
          <div key={item.label} className="px-3 py-2">
            <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-muted-foreground">
              {item.label}
            </p>
            <p className="mt-2 text-sm font-medium text-foreground">
              {item.value}
            </p>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function ToolCallsPanel({
  toolCalls,
  dictionary,
  t,
}: {
  toolCalls: ChatToolCallRecord[];
  dictionary: Dictionary;
  t: Dictionary["chatPage"];
}) {
  const items: CompactCitationListItem[] = toolCalls.map((toolCall, index) => {
    const source =
      dictionary.connectorTypes[
        toolCall.connectorType as keyof Dictionary["connectorTypes"]
      ] ?? toolCall.connectorType;
    const query =
      typeof toolCall.arguments.query === "string"
        ? toolCall.arguments.query.trim()
        : "";
    const title = resolveToolCallTitle(toolCall, t, query);
    const searchResultDetails = (toolCall.searchResults ?? [])
      .slice(0, 5)
      .map((result, resultIndex) => ({
        label: `${t.toolCallMeta.result} ${resultIndex + 1}`,
        value: result.title,
      }));

    return {
      id: toolCall.id ?? `${toolCall.toolName}-${index}`,
      title,
      source,
      sourceUrl: toolCall.sourceUrl,
      snippet: toolCall.error ?? toolCall.resultSummary,
      details: [
        ...(query ? [{ label: t.toolCallMeta.query, value: query }] : []),
        { label: t.toolCallMeta.tool, value: toolCall.toolName },
        { label: t.toolCallMeta.status, value: toolCall.status },
        ...(toolCall.phase
          ? [{ label: t.toolCallMeta.phase, value: toolCall.phase }]
          : []),
        {
          label: t.toolCallMeta.initiatedBy,
          value: toolCall.llmInitiated
            ? t.toolCallMeta.initiatedByLlm
            : t.toolCallMeta.initiatedBySystem,
        },
        ...searchResultDetails,
      ],
    };
  });

  return <CompactCitationList items={items} collapsible={true} />;
}

function resolveToolCallTitle(
  toolCall: ChatToolCallRecord,
  t: Dictionary["chatPage"],
  query: string,
) {
  if (query) {
    return query;
  }

  if (toolCall.title) {
    return toolCall.title;
  }

  const documentId =
    typeof toolCall.arguments.document_id === "string" &&
    toolCall.arguments.document_id.trim()
      ? toolCall.arguments.document_id.trim()
      : null;
  if (documentId) {
    return documentId;
  }

  return t.toolCallFallbackTitle;
}

function formatDurationChip(durationSeconds: number) {
  if (durationSeconds < 1) {
    return `${Math.max(1, Math.round(durationSeconds * 1000))}ms`;
  }
  if (durationSeconds < 10) {
    return `${durationSeconds.toFixed(1)}s`;
  }
  return `${Math.round(durationSeconds)}s`;
}
