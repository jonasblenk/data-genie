import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AdminPageProvider } from "../admin-context";
import { AdminConnectorDetailsDialog } from "./admin-connector-details-dialog";
import { getDictionary } from "@/lib/i18n";
import type { ConnectorDashboardData, ConnectorRecord, SyncJobRecord } from "@/lib/api";

afterEach(() => {
  cleanup();
});

function buildSyncJob(overrides: Partial<SyncJobRecord> = {}): SyncJobRecord {
  return {
    id: "job-1",
    connector_id: "connector-1",
    status: "queued",
    cursor_token: null,
    stats_json: {},
    error_message: null,
    started_at: null,
    finished_at: null,
    created_at: "2026-04-21T10:00:00Z",
    display_status: "queued",
    is_stale: false,
    last_progress_at: null,
    progress_document_count: 0,
    progress_chunk_count: 0,
    progress_processed_batch_count: 0,
    progress_phase: null,
    progress_message: null,
    ...overrides,
  };
}

function buildConnector(overrides: Partial<ConnectorRecord> = {}): ConnectorRecord {
  const queuedJob = buildSyncJob();

  return {
    id: "connector-1",
    connector_type: "jira",
    plugin_id: "jira",
    name: "Engineering Jira",
    status: "active",
    config_json: {},
    has_credentials: true,
    credential: null,
    plugin: null,
    health: {
      sync_state_cursor_token: null,
      sync_state_source_cursor: null,
      plugin_health: {},
      last_success_at: null,
      last_failure_at: null,
      last_failure_message: null,
      last_completed_job_status: null,
      queued_job_count: 1,
      running_job_count: 0,
      stale_running_job_count: 0,
      backlog_job_count: 1,
      oldest_backlog_job_at: queuedJob.created_at,
      oldest_backlog_age_minutes: 5,
      backlog_age_band: "fresh",
      latest_running_job_last_progress_at: null,
      consecutive_failure_count: 0,
      latest_cursor_strategy: null,
      latest_removed_document_count: 0,
      latest_out_of_scope_count: 0,
      latest_ambiguous_scope_count: 0,
      latest_ambiguous_acl_count: 0,
      latest_acl_hidden_count: 0,
      attention_reasons: [],
      is_healthy: true,
    },
    latest_sync_job: queuedJob,
    recent_sync_jobs: [queuedJob],
    updated_at: "2026-04-21T10:00:00Z",
    ...overrides,
  };
}

describe("AdminConnectorDetailsDialog", () => {
  it("shows a stop action for queued sync jobs", async () => {
    const user = userEvent.setup();
    const connector = buildConnector();
    const onCancelSync = vi.fn(async () => {});
    const dict = getDictionary("en");

    render(
      <AdminPageProvider
        value={{
          adminAccessRequired: false,
          data: {} as ConnectorDashboardData,
          dict,
          locale: "en",
        }}
      >
        <AdminConnectorDetailsDialog
          open
          onClose={vi.fn()}
          cancellingJobId={null}
          connector={connector}
          connectingConnectorId={null}
          oauthErrorMessage={null}
          onCancelSync={onCancelSync}
          onConnectPlugin={vi.fn(async () => {})}
        />
      </AdminPageProvider>,
    );

    const stopButton = screen.getByRole("button", { name: dict.connectorsPage.history.stop });
    expect(stopButton).toBeEnabled();

    await user.click(stopButton);

    expect(onCancelSync).toHaveBeenCalledWith(connector.id, connector.recent_sync_jobs[0].id);
  });
});
