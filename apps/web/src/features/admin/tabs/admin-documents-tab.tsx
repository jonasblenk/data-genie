import { Fragment, useState } from "react";
import type { ReactNode } from "react";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ChevronsUpDown, ChevronUp, ChevronDown, ExternalLink, Folder, Search } from "lucide-react";

import { AppSelect } from "@/components/app-select";
import { Button } from "@/components/ui/button";
import { listAdminDocuments } from "@/lib/api";
import type { AdminDocumentRecord } from "@/lib/api";
import { cn } from "@/lib/utils";

import { useAdminPageContext } from "../admin-context";
import { formatDateTime } from "../utils/admin-jobs";

const PAGE_SIZE = 50;

type SortField = "title" | "last_indexed_at" | "source_updated_at" | "created_at" | "chunk_count";
type SortDir = "asc" | "desc";

// ─── Status badge ────────────────────────────────────────────────────────────

function StatusBadge({ status }: { status: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        status === "active" && "bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400",
        status === "deleted" && "bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400",
        status === "hidden" && "bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400",
        status !== "active" && status !== "deleted" && status !== "hidden" && "bg-muted text-muted-foreground",
      )}
    >
      {status}
    </span>
  );
}

// ─── Sort header cell ─────────────────────────────────────────────────────────

function SortTh({
  field,
  label,
  sortBy,
  sortDir,
  onSort,
  className,
}: {
  field: SortField;
  label: string;
  sortBy: SortField;
  sortDir: SortDir;
  onSort: (field: SortField) => void;
  className?: string;
}) {
  const active = sortBy === field;
  const Icon = active ? (sortDir === "asc" ? ChevronUp : ChevronDown) : ChevronsUpDown;
  return (
    <th className={cn("py-2.5 pr-4 text-xs tracking-wide text-muted-foreground whitespace-nowrap", className)}>
      <button
        type="button"
        className="inline-flex items-center gap-1 font-semibold uppercase hover:text-foreground transition-colors"
        onClick={() => onSort(field)}
      >
        {label}
        <Icon className={cn("h-3 w-3", active ? "text-foreground" : "text-muted-foreground/50")} />
      </button>
    </th>
  );
}

// ─── Principal ID chip ──────────────────────────────────────────────────────

function PrincipalChip({ id }: { id: string }) {
  const isGroup = id.startsWith("group:");
  const isUser = !isGroup && (id.startsWith("user:") || id.includes("@"));
  const label = id.replace(/^(user:|group:|application_role:)/, "");
  return (
    <span
      className={cn(
        "inline-flex items-center rounded px-1.5 py-0.5 text-xs font-mono",
        isGroup && "bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-300",
        isUser && "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-300",
        !isGroup && !isUser && "bg-muted text-muted-foreground",
      )}
    >
      {label}
    </span>
  );
}

// ─── Detail section ───────────────────────────────────────────────────────────

function DetailSection({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 space-y-1.5">
      <p className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground/60">{label}</p>
      <div className="flex flex-wrap gap-1.5">{children}</div>
    </div>
  );
}

// ─── Document detail panel ────────────────────────────────────────────────────

function DocumentDetailPanel({ doc }: { doc: AdminDocumentRecord }) {
  const meta = doc.metadata_json;
  const sourceLabel = doc.plugin_label ?? doc.connector_name;

  // Google Drive
  const drivePath = Array.isArray(meta.path) ? (meta.path as string[]) : null;
  const driveOwners = Array.isArray(meta.owners) ? (meta.owners as string[]) : null;
  const driveId = typeof meta.drive_id === "string" ? meta.drive_id : null;

  // Jira
  const jiraAcl =
    meta.jira_acl && typeof meta.jira_acl === "object"
      ? (meta.jira_acl as Record<string, unknown>)
      : null;
  const projectKey = typeof meta.project_key === "string" ? meta.project_key : null;
  const issueKey = typeof meta.issue_key === "string" ? meta.issue_key : null;
  const issueType = typeof meta.issue_type === "string" ? meta.issue_type : null;
  const issueStatus = typeof meta.status === "string" ? meta.status : null;
  const labels = Array.isArray(meta.labels) ? (meta.labels as string[]) : null;
  const commentCount = typeof meta.comment_count === "number" ? meta.comment_count : null;
  const browseHolders =
    jiraAcl && Array.isArray(jiraAcl.browse_holders)
      ? (jiraAcl.browse_holders as Array<{ type: string; value: string }>)
      : null;
  const hasJira = projectKey !== null || jiraAcl !== null;

  return (
    <div className="flex flex-col gap-y-3 border-t border-dashed border-border bg-muted/10 px-6 py-4">
      {/* Row 1 — connector-specific context */}
      {(drivePath?.length || driveOwners?.length) && (
        <div className="flex flex-wrap gap-x-8 gap-y-3">
          {drivePath && drivePath.length > 0 && (
            <DetailSection label="Drive path">
              <span className="flex items-center gap-1 text-xs text-muted-foreground">
                <Folder className="h-3 w-3 shrink-0" />
                {drivePath.join(" / ")}
              </span>
              {driveId && (
                <span className="text-xs font-mono text-muted-foreground">Drive: {driveId}</span>
              )}
            </DetailSection>
          )}

          {driveOwners && driveOwners.length > 0 && (
            <DetailSection label="Owners">
              {driveOwners.map((owner) => (
                <span key={owner} className="inline-flex items-center rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">
                  {owner}
                </span>
              ))}
            </DetailSection>
          )}
        </div>
      )}

      {/* Row 2 — technical metadata + access */}
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <DetailSection label="Source ID">
          <span className="text-xs font-mono text-muted-foreground">{doc.external_id}</span>
        </DetailSection>

        {doc.mime_type && (
          <DetailSection label="MIME type">
            <span className="text-xs font-mono text-muted-foreground">{doc.mime_type}</span>
          </DetailSection>
        )}

        {doc.allowed_principal_ids.length > 0 && (
          <DetailSection label={`Access (​${doc.allowed_principal_ids.length})`}>
            {doc.allowed_principal_ids.map((id) => (
              <PrincipalChip key={id} id={id} />
            ))}
          </DetailSection>
        )}

        {hasJira && (
          <>
            <DetailSection label={`${sourceLabel} record`}>
              <div className="flex flex-wrap items-center gap-1.5">
                {issueKey && (
                  <span className="rounded bg-blue-100 px-1.5 py-0.5 text-xs font-mono font-semibold text-blue-800 dark:bg-blue-900/30 dark:text-blue-300">
                    {issueKey}
                  </span>
                )}
                {issueType && (
                  <span className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">{issueType}</span>
                )}
                {issueStatus && (
                  <span className={cn(
                    "rounded px-1.5 py-0.5 text-xs font-medium",
                    issueStatus.toLowerCase().includes("done") || issueStatus.toLowerCase().includes("closed") || issueStatus.toLowerCase().includes("resolved")
                      ? "bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400"
                      : issueStatus.toLowerCase().includes("progress") || issueStatus.toLowerCase().includes("review")
                        ? "bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-300"
                        : "bg-muted text-muted-foreground",
                  )}>
                    {issueStatus}
                  </span>
                )}
                {commentCount !== null && commentCount > 0 && (
                  <span className="text-xs text-muted-foreground/60">{commentCount} comment{commentCount !== 1 ? "s" : ""}</span>
                )}
              </div>
              {labels && labels.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {labels.map((l) => (
                    <span key={l} className="rounded border border-border bg-background px-1.5 py-0.5 text-xs text-muted-foreground">{l}</span>
                  ))}
                </div>
              )}
            </DetailSection>

            {browseHolders && browseHolders.length > 0 && (
              <DetailSection label={`${sourceLabel} access`}>
                {browseHolders.map((h) => {
                  const isGroup = h.type === "group";
                  const isRole = h.type === "projectRole";
                  const isUser = h.type === "user" || h.type === "applicationUser";
                  return (
                    <span
                      key={`${h.type}:${h.value}`}
                      className={cn(
                        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs",
                        isGroup && "bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-300",
                        isRole && "bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-300",
                        isUser && "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-300",
                        !isGroup && !isRole && !isUser && "bg-muted text-muted-foreground",
                      )}
                    >
                      <span className="font-mono opacity-60 text-[10px]">{isRole ? "role" : h.type}</span>
                      <span className="font-mono">{h.value}</span>
                    </span>
                  );
                })}
              </DetailSection>
            )}
          </>
        )}
      </div>
    </div>
  );
}

// ─── Table row ───────────────────────────────────────────────────────────────

function DocumentRow({
  doc,
  isExpanded,
  onToggle,
}: {
  doc: AdminDocumentRecord;
  isExpanded: boolean;
  onToggle: () => void;
}) {
  return (
    <tr className="border-b border-border last:border-0 hover:bg-muted/30 transition-colors">
      <td className="py-3 pl-3 pr-0">
        <button
          type="button"
          aria-expanded={isExpanded}
          aria-label={isExpanded ? "Collapse details" : "Expand details"}
          onClick={onToggle}
          className="flex h-5 w-5 items-center justify-center rounded text-muted-foreground/40 hover:bg-muted hover:text-foreground transition-colors"
        >
          {isExpanded ? (
            <ChevronDown className="h-3.5 w-3.5" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5" />
          )}
        </button>
      </td>
      <td className="py-3 pr-4 text-sm font-medium text-foreground max-w-xs">
        {doc.source_url ? (
          <a
            href={doc.source_url}
            target="_blank"
            rel="noreferrer"
            className="flex min-w-0 items-center gap-1 hover:text-primary"
            title={doc.title}
          >
            <span className="truncate">{doc.title}</span>
            <ExternalLink className="h-3.5 w-3.5 shrink-0 text-primary" />
          </a>
        ) : (
          <span className="block truncate" title={doc.title}>
            {doc.title}
          </span>
        )}
      </td>
      <td className="py-3 pr-4 text-sm text-muted-foreground whitespace-nowrap">
        {doc.connector_name}
      </td>
      <td className="py-3 pr-4 text-sm whitespace-nowrap">
        <StatusBadge status={doc.status} />
      </td>
      <td className="py-3 pr-4 text-sm text-muted-foreground whitespace-nowrap">
        {doc.embedding_model ?? <span className="text-muted-foreground/50">—</span>}
      </td>
      <td className="py-3 pr-4 text-sm text-muted-foreground whitespace-nowrap tabular-nums">
        {doc.chunk_count}
      </td>
      <td className="py-3 pr-4 text-sm text-muted-foreground whitespace-nowrap">
        {doc.last_indexed_at ? formatDateTime(doc.last_indexed_at) : <span className="text-muted-foreground/50">—</span>}
      </td>
      <td className="py-3 pr-4 text-sm text-muted-foreground whitespace-nowrap">
        {doc.source_updated_at ? formatDateTime(doc.source_updated_at) : <span className="text-muted-foreground/50">—</span>}
      </td>
      <td className="py-3 pr-4 text-sm text-muted-foreground whitespace-nowrap">
        {formatDateTime(doc.created_at)}
      </td>
    </tr>
  );
}

// ─── Shared column widths (keeps header + body tables aligned) ───────────────

function TableCols() {
  return (
    <colgroup>
      <col style={{ width: 36 }} /> {/* expand toggle */}
      <col style={{ width: 300 }}/> {/* title */}
      <col style={{ width: 115 }} />
      <col style={{ width: 65 }} />
      <col style={{ width: 175 }} />
      <col style={{ width: 70 }} />
      <col style={{ width: 130 }} />
      <col style={{ width: 140 }} />
      <col style={{ width: 125 }} />
    </colgroup>
  );
}

// ─── Main component ──────────────────────────────────────────────────────────

export function AdminDocumentsTab() {
  const { adminAccessRequired, data } = useAdminPageContext();
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [connectorId, setConnectorId] = useState<string>("");
  const [sortBy, setSortBy] = useState<SortField>("last_indexed_at");
  const [sortDir, setSortDir] = useState<SortDir>("desc");
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());

  function toggleExpanded(id: string) {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const { data: pageData, isFetching } = useQuery({
    queryKey: ["admin-documents", page, PAGE_SIZE, connectorId || null, appliedSearch || null, sortBy, sortDir] as const,
    queryFn: () =>
      listAdminDocuments({
        page,
        pageSize: PAGE_SIZE,
        connectorId: connectorId || null,
        search: appliedSearch || null,
        sortBy,
        sortDir,
      }),
    placeholderData: keepPreviousData,
    enabled: !adminAccessRequired,
  });

  const items = pageData?.items ?? [];
  const total = pageData?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const pageStart = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const pageEnd = Math.min(page * PAGE_SIZE, total);

  function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    setAppliedSearch(searchInput);
    setPage(1);
  }

  function handleSort(field: SortField) {
    if (field === sortBy) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(field);
      setSortDir("desc");
    }
    setPage(1);
  }

  const sortThProps = { sortBy, sortDir, onSort: handleSort };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      {/* Toolbar */}
      <div className="flex shrink-0 flex-wrap items-center gap-3">
        <form onSubmit={handleSearch} className="flex items-center gap-2">
          <div className="relative">
            <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <input
              className="h-8 w-56 rounded-md border border-input bg-background pl-8 pr-3 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
              placeholder="Search by title…"
              value={searchInput}
              onChange={(e: React.ChangeEvent<HTMLInputElement>) => setSearchInput(e.target.value)}
            />
          </div>
          <Button type="submit" variant="outline" className="h-8 px-3 text-sm">
            Search
          </Button>
        </form>

        <div className="ml-auto flex items-center gap-3">
          <AppSelect
            name="connector-filter"
            ariaLabel="Filter by connector"
            value={connectorId}
            size="compact"
            options={[
              { value: "", label: "All connectors" },
              ...data.connectors.map((c) => ({ value: c.id, label: c.name })),
            ]}
            onChange={(value) => {
              setConnectorId(value);
              setPage(1);
            }}
          />
          <span className="text-sm text-muted-foreground tabular-nums whitespace-nowrap">
            {total.toLocaleString()} document{total !== 1 ? "s" : ""}
          </span>
        </div>
      </div>

      {/*
        Three-section layout inside a single overflow-x-auto container so
        horizontal scrolling is uniform across header, body and footer.
        Only the body div has overflow-y-auto — that's the only scrollbar.
      */}
      <div className="app-shell-card min-h-0 flex-1 overflow-hidden">
        <div className="flex h-full flex-col">

          {/* Fixed header */}
          <div className="shrink-0 border-b border-border bg-muted/50 pr-2">
            <table className="w-full table-fixed text-left">
              <TableCols />
              <thead>
                <tr>
                  <th className="w-9 py-2.5" />
                  <SortTh field="title" label="Title" {...sortThProps} className="pl-0" />
                  <th className="py-2.5 pr-4 text-xs font-semibold uppercase tracking-wide text-muted-foreground whitespace-nowrap">Connector</th>
                  <th className="py-2.5 pr-4 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Status</th>
                  <th className="py-2.5 pr-4 text-xs font-semibold uppercase tracking-wide text-muted-foreground whitespace-nowrap">Embedding model</th>
                  <SortTh field="chunk_count" label="Chunks" {...sortThProps} />
                  <SortTh field="last_indexed_at" label="Last synced" {...sortThProps} />
                  <SortTh field="source_updated_at" label="Source updated" {...sortThProps} />
                  <SortTh field="created_at" label="First synced" {...sortThProps} />
                </tr>
              </thead>
            </table>
          </div>

          {/* Scrollable rows — the only element with a scrollbar */}
          <div className="min-h-0 flex-1 overflow-y-auto">
            <table className={cn("w-full table-fixed text-left", isFetching && "opacity-60 transition-opacity")}>
              <TableCols />
              <tbody>
                {items.length === 0 ? (
                  <tr>
                    <td colSpan={9} className="py-12 text-center text-sm text-muted-foreground">
                      {isFetching ? "Loading…" : "No documents found."}
                    </td>
                  </tr>
                ) : (
                  items.map((doc) => (
                    <Fragment key={doc.id}>
                      <DocumentRow
                        doc={doc}
                        isExpanded={expandedIds.has(doc.id)}
                        onToggle={() => toggleExpanded(doc.id)}
                      />
                      {expandedIds.has(doc.id) && (
                        <tr>
                          <td colSpan={9} className="p-0">
                            <DocumentDetailPanel doc={doc} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* Fixed footer */}
          <div className="shrink-0 border-t border-border bg-muted/50 px-4 py-2.5">
            <div className="flex items-center justify-between">
              <span className="text-sm text-muted-foreground tabular-nums">
                {total === 0 ? "No results" : `${pageStart}–${pageEnd} of ${total.toLocaleString()}`}
              </span>
              <div className="flex items-center gap-1">
                <Button
                  variant="outline"
                  className="h-8 w-8 p-0"
                  disabled={page <= 1 || isFetching}
                  onClick={() => setPage((p) => p - 1)}
                  aria-label="Previous page"
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>
                <span className="min-w-20 text-center text-sm text-muted-foreground tabular-nums">
                  {page} / {totalPages}
                </span>
                <Button
                  variant="outline"
                  className="h-8 w-8 p-0"
                  disabled={page >= totalPages || isFetching}
                  onClick={() => setPage((p) => p + 1)}
                  aria-label="Next page"
                >
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          </div>

        </div>
      </div>
    </div>
  );
}
