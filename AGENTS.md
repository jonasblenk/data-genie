# Data Genie Agent Guide

## Project Overview

Data Genie is an internal AI copilot deployed on GCP. The first release is a single-tenant, web-only product for 50-200 users with company SSO, multi-provider chat, Jira and Google Drive ingestion, RAG with citations, and Jira connector write actions gated by user approval.

Core stack:
- `Vite`
- `React`
- `TanStack Router`
- `TypeScript`
- `shadcn/ui`
- `Tailwind CSS`
- `FastAPI`
- `Python`
- `LlamaIndex`
- `PostgreSQL + pgvector`
- `Google Cloud Storage`
- `Redis`
- `Cloud Run`
- `Terraform`

## Repo Layout

Target structure:
- `apps/web`: Vite React app with TanStack Router routes, chat UI, admin UI, auth-aware frontend flows
- `apps/api`: FastAPI app for chat, retrieval, approvals, connectors, and admin APIs
- `apps/worker`: background jobs for sync, parsing, embeddings, and retries
- `packages/data_genie_plugin_base`: shared plugin API and worker runtime contracts, registries, and loaders
- `packages/data_genie_plugin_jira`: Jira plugin metadata plus Jira-specific API and worker behavior
- `packages/data_genie_plugin_google_drive`: Google Drive plugin metadata plus Google Drive-specific API and worker behavior
- `packages/shared`: shared contracts, config constants, and cross-app types
- `infra/terraform`: GCP infrastructure modules and environment stacks
- `.codex/skills`: repo-local skills for repeated engineering workflows

Ownership expectations:
- Keep frontend concerns in `apps/web`.
- Keep HTTP APIs and orchestration entrypoints in `apps/api`.
- Keep scheduled and async processing in `apps/worker`.
- Keep connector plugin runtime contracts in `packages/data_genie_plugin_base`.
- Keep Jira-specific connector logic in `packages/data_genie_plugin_jira`.
- Keep Google Drive-specific connector logic in `packages/data_genie_plugin_google_drive`.
- Keep source-of-truth interfaces shared through `packages/shared`.
- Keep all cloud infrastructure changes in `infra/terraform`.

## Non-Negotiable Rules

- Manage GCP infrastructure only through Terraform.
- Use `shadcn/ui` primitives and Tailwind utilities for UI work.
- All user-facing copy must be internationalized with German and English from the start.
- All pages must support both light mode and dark mode.
- Use `Cloud Run` for app deployment in v1 unless the plan is explicitly changed.
- Use `PostgreSQL + pgvector` for vector retrieval in v1.
- Use `LlamaIndex` as the orchestration layer, not as the system of record.
- Keep canonical connector state, chat state, approvals, ACLs, and audit records in Postgres.
- Enforce source-derived ACLs during retrieval for every user-facing answer.
- Always return citations for RAG-backed responses.
- Require explicit user confirmation before any connector write action executes.
- Persist audit events for connector changes, sync runs, retrieval context, tool calls, approvals, and action execution.

## Product Defaults

- Deployment model: single-tenant on GCP
- UI surface: web only
- UI locales: German and English
- UI themes: light and dark mode on every page
- Auth: company SSO via OIDC
- Initial connectors: Jira and Google Drive
- Initial connector write scope: Jira only
- Sync model: scheduled incremental sync
- Google Drive scope: Shared Drives and selected folders only
- Embeddings: one corpus-wide embedding model in v1
- Generation: provider abstraction for OpenAI, Anthropic, Gemini, and Mistral

## Current Progress

Current implementation status as of the latest repo state:

- Current phase:
  - The repo has moved beyond initial scaffolding and is now between phase 3 and phase 4 of the implementation plan.
  - Connector management, first-pass real ingestion, and retrieval preview are in place.
  - The plugin-architecture cutover is now largely in place: shared plugin runtime contracts exist, Jira and Google Drive behavior now live primarily in plugin packages, and app surfaces are expected to consume generic plugin APIs instead of adding new connector-specific branches.
  - Provider-routed chat preview now exists in a still-narrow OpenAI- plus Anthropic-backed path, bearer-token-backed OIDC verification plus frontend callback scaffolding now exist, and Jira approval-gated write actions now exist in a narrow inline chat path, but full multi-provider streaming, end-to-end real auth rollout, and broader approval-gated write coverage are still not implemented.

- Workspace/bootstrap:
  - `pnpm` workspace and `uv` Python workspace are in place.
  - Local dev commands now exist for web, API, worker, Postgres, API migrations, one-off sync execution, the worker HTTP service, bounded worker HTTP drains, the worker polling loop, and a runtime-aligned local stack path for the built web server plus worker service.
  - The web app has been migrated from Next.js to `Vite` + `React` + `TanStack Router`.
  - Reproducible container build paths now exist for the web, API, and worker services via app-local Dockerfiles plus root image build commands.
  - Terraform environment stacks and a reusable Cloud Run module are scaffolded under `infra/terraform`.
  - Terraform now also wires a dedicated worker Cloud Run service plus a Cloud Scheduler-triggered bounded sync drain path, and it now distributes a Secret Manager-backed worker drain shared secret into the worker runtime and scheduler headers.
  - The runtime-served web path now has explicit smoke coverage both for the built Node server in isolation and for a runtime stack that boots API, worker, and built web together, covering `/health`, `/api/bootstrap`, `runtime-config.js` injection, immutable asset delivery, the runtime-aligned service wiring, basic cross-service startup expectations, the worker drain shared-secret guard when configured, the API-backed worker drain path, and stale-job requeue handling through that API-backed drain flow.

- Web app:
  - Locale-aware routes exist for home, chat, connectors, and retrieval.
  - The UI already supports German and English plus light and dark mode across the current routes.
  - The web build now has an explicit runtime-serving path for Cloud Run, including a lightweight Node server that serves the built Vite assets, exposes `/health`, and injects `VITE_API_BASE_URL` through `runtime-config.js` at container runtime.
  - The connectors admin page can create connectors, edit connector settings, rotate credential metadata, queue syncs, and display latest sync, recent sync history, structured source cursor state, backlog and failure-streak health details, and recent bounded worker drain runs.
  - The connectors admin page can now also trigger a bounded worker drain through the API so the existing v1 operations surface is no longer read-only about worker processing.
  - Recent worker drain cards now surface richer operational drilldowns, including claimed job counts and IDs, idle polls, run-limit reach state, request IDs, run windows, durations, and surfaced drain errors.
  - The connectors admin page now also acts as the primary worker-operations surface for v1, with a higher-level operations overview that highlights unhealthy connectors, backlog-aging signals, stalled queues, and recent warning or failed worker drain runs.
  - The connectors admin page now also surfaces latest sync-risk telemetry from ingestion, including cursor strategy plus fail-closed removals, out-of-scope changes, ambiguous scope transitions, and ambiguous or hidden ACL signals at both the connector-health level and in recent sync-job history.
  - Retrieval and chat preview pages are wired to the current API contracts and preserve localized copy plus theme support.
  - The chat page now also surfaces provider-routed generation metadata when available, including provider, model, and token usage, so the current OpenAI- and Anthropic-backed path is visible in the product instead of being audit-only.
  - Chat now presents approval as the primary UX direction for future Jira write actions, and the standalone approvals route has been removed so the web app no longer implies a separate user-facing approval workspace.
  - The inline chat approval card now creates real Jira approval requests, selects from available Jira connectors, and lets the requester confirm, reject, and execute the action inline instead of stopping at a static preview-only placeholder.
  - The OIDC sidebar flow now also recovers from rejected stored bearer tokens by clearing the bad local token, preserving provider metadata, and surfacing a localized error hint instead of leaving the browser in a stale authenticated-looking state.
  - The OIDC callback flow now also clears stale PKCE verifier, state, and redirect markers when the provider returns an error or the token exchange cannot be completed, so a failed sign-in does not poison the next retry.

- API foundation:
  - Initial FastAPI route groups exist for bootstrap, auth, connectors, retrieval, chat, and health.
  - Alembic foundation migration and SQLAlchemy models exist for users, principals, connectors, sync jobs, source documents, chunks, chat state, approvals, and audit events.
  - Shared API plugin runtime contracts, registries, and loaders now live in `packages/data_genie_plugin_base`, and `ConnectorService` now resolves plugin behavior through that runtime instead of growing new connector-type branches.
  - Connector APIs now support catalog, list, create, detail, update, job listing, manual sync queueing, and recent worker drain audit listing for the admin UI.
  - Connector summaries now include credential metadata, latest sync job metadata, and connector health details for the admin UI, including structured source cursor state plus backlog, running-job, oldest-backlog, and consecutive-failure metrics.
  - Generic plugin API routes now exist for plugin catalog discovery, connector-scoped auth start and exchange, and plugin-scoped resource and action dispatch, and the user-settings auth surface is now plugin-generic rather than Jira-shaped.
  - Worker drain APIs now return a structured drain summary alongside raw audit metadata so the admin UI can render runtime and error drilldowns without re-parsing ad hoc fields in the browser.
  - The API now also exposes an admin-triggered worker drain operation that proxies to the worker service with the configured shared-secret header, can optionally ask the worker to requeue stale running jobs before draining, returns the bounded drain summary back to the web admin surface, and now forwards the originating request ID through to the worker so cross-service drain audits stay correlated.
  - Connectors APIs now also expose an aggregate operations summary for the admin UI, including unhealthy-connector counts, backlog-aging rollups, recent warning or failed worker drain counts, and a compact list of connectors needing intervention.
  - Connector health and operations APIs now also surface latest sync-risk counters from ingestion, including cursor strategy, explicit fail-closed removal counts, out-of-scope counts, ambiguous scope counts, ambiguous ACL counts, and hidden-ACL counts, and they now roll those signals into connector attention reasons plus operations-summary rollups for ACL gaps, scope gaps, and fail-closed removals without inferring every removal as fail-closed.
  - Runtime smoke coverage now also exercises the API-backed worker drain path end to end against a real worker HTTP runtime, not just the raw worker endpoint in isolation, including a stale-job requeue flow.

- Auth and ACL foundation:
  - Development auth via request headers is in place for local work.
  - Authenticated actors are persisted into `users`, `principals`, and `user_principals` during connector mutations.
  - Authenticated actors are now also persisted during authenticated session reads and retrieval execution so actor state is no longer limited to connector mutations and chat preview.
  - Authenticated routes now persist actor state through shared auth dependencies at the route boundary across session reads, connector admin surfaces, chat preview, retrieval, and approvals, so current API flows no longer rely on transient header-only actor state or route-local persistence helpers.
  - Request actor resolution is now cached on `request.state`, so middleware and downstream dependencies do not re-verify the same bearer token or re-parse the same dev-auth headers multiple times within one request.
  - Persisted actor resolution is now also cached on `request.state`, so route-boundary auth persistence commits at most once per request even when multiple persisted auth dependencies are involved.
  - Invalid OIDC bearer tokens now fail closed with `401` responses instead of surfacing as internal errors, while still preserving the single-verification-per-request behavior through the cached actor resolution path, and expired bearer tokens now fail closed with a distinct `token_expired` auth-error code.
  - Auth failures that carry an auth-error code now also return that machine-readable code in the JSON response body in addition to the existing response header, so clients do not have to rely on header parsing alone for recovery logic.
  - The web session bootstrap path now retries unauthenticated session discovery after a `401` from a rejected OIDC bearer token so provider metadata remains available for recovery UX and renewed sign-in, and expired bearer tokens now surface a distinct expiry-specific message instead of collapsing into the generic invalid-token path.
  - Auth session payloads now surface the verified OIDC token expiry timestamp, and the web client now drops expired stored OIDC bearer tokens before they are sent back to the API so stale local tokens fail closed without repeatedly poisoning authenticated-looking requests.
  - OIDC-backed actor persistence now keys users by the token subject instead of the mutable email address, while development auth continues to key by email.
  - Auth route-boundary persistence coverage now also includes approvals mutations so the newer authenticated surfaces stay aligned with the shared auth dependency path.
  - Approval mutations are now also requester-scoped by default, with admin override retained, so non-admin actors can only approve, reject, or execute Jira write actions that they themselves requested from chat.
  - Principal IDs are normalized to canonical `user:<id>` / `group:<id>` values on the API side and worker ingestion side.
  - Retrieval continues to enforce source-derived ACLs against chunk metadata.

- Connector setup and sync execution:
  - Worker sync processing can claim queued jobs, fetch source payloads, normalize source documents, generate chunk candidates, persist documents and chunks, and write audit events.
  - Shared worker plugin runtime contracts, registries, and loaders now live in `packages/data_genie_plugin_base`, and Jira plus Google Drive fetch, auth, ACL, path, payload, query, and normalization logic now live in their plugin packages instead of app-layer connector folders.
  - Worker sync completion updates connector status to `active` on success and `error` on failure.
  - Jira sync now paginates source results, applies timeout/retry/backoff behavior, persists an explicit issue-search cursor (`updated_after` plus issue-id tie-breaks), reuses the structured `source_cursor` ahead of the legacy `cursor_token` on repeated runs, and forces full deletion reconciles when the reconcile interval elapses or the configured Jira project scope changes.
  - For v1, Jira remains on the issue-search cursor plus periodic full reconcile strategy for deletes and scope transitions; a Jira-native delta or changelog path remains deferred unless pilot evidence shows the current model is insufficient.
  - Google Drive sync now supports hierarchy-aware path resolution, explicit tombstone handling, a change-token incremental path after an initial full snapshot, invalid change-token recovery, fail-closed removal of previously indexed documents when incremental updates lose clean ACL evidence, fail-closed removal when Drive change entries lose usable file metadata entirely, explicit fail-closed removal counters in worker sync stats, a targeted fallback to ancestor-folder permissions when file-level ACL payloads are empty and no connector-level default ACL baseline is configured, a final shared-drive-root permission fallback when nearer inherited ACL evidence is absent, and folder-scoped My Drive listing fallback that treats the actively listed folder as scope evidence when Drive omits parent metadata on returned files.
  - Google Drive incremental sync now also treats selected-folder change entries that lose parent metadata as ambiguous scope transitions instead of destructive out-of-scope removals, preserving already indexed documents until scope can be re-proven.
  - Google Drive sync now also resets stored Drive cursors through a safe full re-list when the configured Drive or folder scope changes, so old change tokens are not reused across scope migrations.
  - Sync cursor state is stored in connector config and reused across sync runs as both a legacy `cursor_token` and a structured source-specific `source_cursor`, with explicit cursor and deletion strategy metadata persisted for Jira.
  - Raw and parsed source artifacts can be persisted either locally for development or to GCS buckets in deployed environments.
  - Retrieval tests now cover hardened indexed Google Drive output shapes in addition to ACL filtering and citation behavior.
  - Worker fetcher and processor tests now cover Jira project-scope reconcile behavior, repeated incremental Jira cursor reuse, Google Drive move or reparent edge cases, invalid change-token recovery, explicit removals, explicit fail-closed removal counting for hidden ACL and missing-file cases, fail-closed handling for missing incremental file metadata, ambiguous ACL fail-closed handling, Drive ACL loss/recovery transitions, inherited ACL recovery from parent-folder permissions, shared-drive-root ACL fallback, and inherited folder-level organizer/domain ACL indexing at the worker boundary.
  - Worker processor boundary coverage now also proves that ambiguous Google Drive change entries with missing parent metadata remain non-destructive while still advancing the stored change-token sync state.
  - A worker HTTP server exists for bounded queue draining, Terraform schedules that path through Cloud Scheduler, drain responses now include aggregate processing telemetry plus timing and run-window metadata, worker drain runs persist dedicated audit events with structured failure metadata including exception type, the drain endpoint can now be protected by a shared-secret header that is wired through Terraform for deployed environments, and worker drain audit events now honor forwarded request IDs from the API boundary when present.
  - Worker drain responses and audit summaries now also surface stale-job requeue details, including the requeued job IDs and the timeout window used for requeue detection, so API-triggered drain operations expose that operational context without ad hoc parsing.
  - Runtime smoke coverage now exercises both the unauthorized and authorized worker drain path against the real worker HTTP runtime instead of stopping at the shared-secret rejection path.
  - Connector health summaries now derive explicit attention reasons and backlog age bands so repeated worker failures and prolonged backlog are visible without manual audit-event inspection.
  - Connector API tests now include higher-boundary route cases that exercise real connector serialization, health surfacing, worker-drain serialization, and operations-summary aggregation through the FastAPI route layer rather than only through fake service payloads.

- Retrieval and chat preview:
  - Retrieval API returns ACL-filtered results with citations.
  - Chat preview API builds deterministic grounded answers from retrieval hits and returns citations.
  - Chat tool registration, retrieval authorization, chat guidance, approval preview payloads, citation labels, and plugin-aware auth metadata now flow through the plugin runtime so the web app can render plugin-owned behavior without hardcoded Jira-only assumptions.
  - Chat responses now also return generation-provider metadata when provider-backed generation succeeds, including provider name, model name, and token-usage totals.
  - Provider-backed chat preview now supports both OpenAI and Anthropic runtime adapters, while Gemini and Mistral remain saved-for-later configuration options rather than executable runtime paths.
  - Chat responses now also surface provider-generation failure details when the API falls back from provider-backed generation to the deterministic preview path, so provider-specific fallback behavior is no longer audit-only.
  - Retrieval and chat tests now also cover hardened Google Drive indexed output where access is derived from inherited organizer or domain ACLs instead of direct file-level user grants.
  - Provider-routed generation and streaming are not implemented yet.

- Connector write approvals:
  - Jira approval APIs now support listing approval-capable Jira connectors for the chat UI in addition to create, approve, reject, execute, and history flows.
  - The inline chat approval experience now creates real Jira approval records and can drive requester-confirmed approval and single execution end to end through the existing approval APIs.

- Plugin architecture:
  - Dedicated plugin-local translation files now exist for Jira and Google Drive, and plugin-facing i18n is expected to live with the plugin package rather than only in the web app dictionary.
  - Search and chat source selection remain connector-type based for retrieval-domain semantics, while plugin identity augments auth, action, approval, citation, and admin behavior.
  - The remaining known validation gap is broader route-style FastAPI `TestClient` coverage in this exec environment; targeted plugin registry, worker, web, and non-`TestClient` API validation has already been exercised, and the blocked route-boundary suites should be rerun in a less constrained environment before treating the cutover as fully verified.

- Pilot hardening and deployment completeness:
  - A repository-level GitHub Actions CI workflow now runs web lint and typecheck, the web runtime smoke test, API tests, and worker tests on pushes to `main` and on pull requests.
  - Root package scripts now expose a `ci:verify` path plus a dedicated web runtime smoke command so the same verification path can be used both locally and in CI.

- Deferred areas:
  - Real chat-driven approval-gated connector tool flows are now partially implemented for Jira comment actions through the inline chat card, but broader tool coverage, thread persistence, and richer multi-step approval UX are still not implemented.
  - Real OIDC login flow is still not implemented end to end; the current repo has bearer-token verification, frontend PKCE callback scaffolding, sign-in initiation wiring, and expired-token-specific plus invalid-token recovery UX, but it still lacks the final production session, token-refresh, and rollout path.
  - Jira still lacks a more production-grade source-native delta or deletion signal beyond the current search cursor plus periodic full reconcile strategy kept for v1.
  - Google Drive change-token sync is in place, but production hardening is still incomplete around organizer or domain-wide access edge cases that still do not surface cleanly from Drive permission payloads, token edge cases, and broader source-specific move or scope transitions.
  - CI now exists for verification, but release automation for building, tagging, and publishing the new web, API, and worker images expected by Terraform is still not implemented.

## Implementation Priorities

Build in this order:
1. Repo bootstrap and shared project tooling
2. Auth, schema, and audit foundations
3. Connector setup, sync state, and ingestion pipeline
4. Retrieval, chat streaming, and citation UX
5. Connector write approvals and Jira tools
6. Pilot hardening, evaluation, and observability

Do not jump ahead to broader abstractions or extra connectors before the current phase is stable.

## Next Tasks

Prioritize the next work in this order:

1. Real connector ingestion hardening
   - Keep the current Jira issue-search cursor plus periodic full reconcile model for v1 unless pilot evidence shows delete or scope-transition gaps that justify a Jira-native delta or changelog path.
   - Continue hardening the Google Drive path beyond the new shared-drive-root ACL fallback, fail-closed missing-file handling, scope-change cursor reset, and folder-scoped My Drive listing fallback for omitted parent metadata, especially around organizer or domain-wide access that still does not surface clearly through Drive permissions and around ambiguous move or scope transitions that should remain non-destructive until scope is provable.
   - Expand connector-level coverage upward from the newer route-boundary connector health, worker-drain, operations-summary, retrieval, and chat cases into broader API or worker boundary tests that exercise the explicit fail-closed removal counters, sync-state behavior, and attention rollups against less scaffolded indexed connector output, especially around inherited ACL recovery and remaining Google Drive scope ambiguity.
   - Preserve the plugin-package ownership model while doing this work: new source-specific ingestion, ACL, tool, and health behavior belongs in the relevant plugin package, not in fresh app-layer connector branches.

2. Worker orchestration hardening
   - Continue validating the new local runtime-aligned stack path against Cloud Run expectations, building on the new runtime-stack smoke coverage, the new API-backed drain operation, the new authorized worker-drain runtime smoke, the newer stale-job requeue drain coverage, the new failure-audit coverage, the newer request-ID forwarding and cross-service drain audit correlation, the new requeue-telemetry surfacing, and the newer sync-risk operations surfacing with checks that move beyond health and config wiring into additional API-driven operational flows and, when practical, authorized bounded worker drains against a runtime that has a real database behind it.
   - Validate the new deployed worker-drain shared-secret wiring end to end in Terraform-backed environments and confirm the Secret Manager access, Cloud Scheduler header delivery, and Cloud Run invocation path behave as expected.
   - Keep recent worker drain history on the connectors admin surface for v1 unless a broader cross-product admin area becomes necessary.
   - Add deeper audit or per-connector drilldowns only if the current operations overview still leaves repeated worker failures, backlog incidents, or ingestion-driven ACL or scope warnings ambiguous during pilot usage.

3. Auth hardening
   - Keep actor/session persistence aligned through the shared auth dependencies for future authenticated routes so new surfaces do not regress back to transient actor-only behavior or back to email-keyed OIDC identities, and preserve the newer single-persistence-per-request behavior when additional route-boundary dependencies are introduced.
   - Preserve the new per-request actor-resolution caching as auth evolves so real OIDC verification is still performed once per request instead of repeatedly within middleware and dependencies.
   - Complete the real OIDC path after the current local-dev auth flow and schema usage are stable, including the remaining production session semantics, token-refresh behavior, any additional machine-readable auth-error handling needed beyond the current invalid- and expired-token cases, and release-safe rollout configuration now that sign-in initiation, callback completion, invalid-token recovery UX, stale-callback-state cleanup, token-expiry surfacing, and expired-local-token rejection are in place.

4. Retrieval and chat evolution
   - Keep citations and ACL enforcement intact while extending the newer provider-metadata path beyond the current OpenAI and Anthropic runtime adapters into broader provider routing and eventually streaming.
   - Avoid introducing broad provider abstractions that outpace the current chat preview needs.
   - Add tests that cover retrieval behavior against indexed connector output as ingestion gets less scaffolded, and continue expanding chat coverage around provider-backed answers, provider-specific request or response handling, surfaced fallback metadata, and fallback behavior.

5. Connector write approvals
   - Build on the new inline Jira comment approval flow so chat can cover richer Jira write actions while still preserving requester confirmation, explicit approval state, and single-execution semantics in Postgres and audit records.
   - Decide how inline chat approvals should persist across refreshed or resumed chat sessions before broadening the tool surface.

6. Pilot hardening and deployment completeness
   - Build on the new CI workflow with release automation that builds, tags, and publishes the web, API, and worker container images expected by Terraform.
   - Expand verification coverage for the migrated web app beyond the current runtime smoke path, especially route-level tests and localized/theme-aware UI checks on touched pages such as chat and connectors.
   - Decide whether Cloud Run delivery should keep relying on runtime-injected `runtime-config.js` for the web service or add a more opinionated release wrapper around environment promotion.

## Architecture Guardrails

- Separate generation-provider routing from the embedding pipeline.
- Keep plugin runtime contracts and registries in `packages/data_genie_plugin_base`.
- Keep connector-specific fetch, normalization, auth, approval, live-read, and write behavior isolated inside the relevant plugin package.
- Consume connector-specific behavior through generic plugin APIs and registries instead of adding new connector-type branches in `apps/api`, `apps/worker`, or `apps/web`.
- Keep plugin-facing i18n with the plugin itself via plugin-local translation files; the web app should render plugin metadata returned by the API rather than hardcoding plugin copy.
- Keep database connector types (`jira`, `google_drive`) as the persisted source-domain identifiers for now; map plugin behavior onto those identifiers rather than replacing them.
- Store raw source artifacts in GCS and normalized metadata in Postgres.
- Make sync jobs incremental and idempotent.
- Keep retrieval filters explicit and ACL-aware.
- Treat approval flow as part of the product, not a logging add-on.
- Remove old connector-specific compatibility wrappers and duplicate route shapes during plugin cutover work instead of preserving parallel fallback APIs unless persisted-data compatibility requires a temporary read-path fallback.

## Coding Conventions

- Prefer TypeScript in frontend and shared packages.
- Prefer Python in API, worker, and AI pipeline code.
- Use clear adapter boundaries for model providers and external connectors.
- Keep DTOs and shared types explicit; do not leak ORM models into public APIs.
- Avoid speculative abstractions for future connectors or clouds.
- Keep files and modules aligned to the planned repo layout.
- Do not hardcode user-facing copy directly into components without routing it through the i18n layer.
- Treat theme support as a product requirement, not a later enhancement.

## File And Module Conventions

- Split files by responsibility, not just by size. If a file mixes routing, orchestration, parsing, persistence, copy, and UI or state logic, move each concern into its own module.
- Treat 200 to 300 lines as a soft warning for application code. If a file passes that range and has more than one primary responsibility, split it.
- Keep route files, API entrypoints, and worker entrypoints thin. They should compose feature modules, not contain the feature implementation.
- Organize feature code by domain first, then by responsibility inside the domain. Prefer folders such as `components`, `hooks`, `services`, `types`, `schemas`, `constants`, and `tests` only when they clearly reduce file size and coupling.
- Isolate connector-specific code in its own folder per source. Jira and Google Drive logic should not share implementation files unless the code is truly source-agnostic.
- Keep connector folders self-contained: fetchers, normalizers, cursor or sync-state handling, ACL handling, source-specific API calls, and source-specific tests belong together.
- Use a small registry or adapter layer to select connector implementations. Do not put multiple connectors in one generic file or create a shared connector bucket that mixes source logic.
- Keep shared code only when two or more domains need the same behavior. If a helper exists only to support one connector or one feature, keep it local to that feature.
- Prefer composition roots over large monoliths. A large file is acceptable only when it is mainly wiring, registration, or dependency injection.
- Add or move code in small increments. When a feature grows, split the feature module before adding a new layer of abstraction.

## Verification Expectations

For touched areas, run the smallest meaningful verification set and report what was or was not run.

Minimum expectations:
- Frontend: lint, typecheck, and targeted component or route tests
- Frontend UI: verify both German and English render paths and both light and dark themes for touched pages
- API and worker: unit tests for touched logic plus targeted integration tests where behavior crosses boundaries
- Python type checking: run repo-level Pyright validation with `uvx pyright` or `pnpm typecheck:py`; `pnpm typecheck:py:pnpm` is also available when using the Node toolchain.
- Retrieval: tests covering ACL filtering, citations, and idempotent indexing behavior
- Connector tools and approvals: tests covering approval creation, denial, confirmation, single execution semantics, and connector-scoped tool execution boundaries
- Terraform: `terraform fmt`, `terraform validate`, and a plan for the touched environment

## Skills

Use these local skills when the task matches:
- `.codex/skills/project-bootstrap/SKILL.md`: repo scaffolding, app boundaries, shared packages, CI bootstrap
- `.codex/skills/gcp-terraform/SKILL.md`: GCP infrastructure, Terraform modules, IAM, Cloud Run, Cloud SQL, GCS, Redis, Scheduler, secrets
- `.codex/skills/llamaindex-copilot/SKILL.md`: ingestion, retrieval, citations, provider abstraction, ACL-aware RAG, connector-scoped tools, and approval flows

## Working Rules for Future Changes

- Preserve alignment with this guide unless the product plan changes.
- Prefer small, reviewable increments that move the current phase forward.
- If a requested change conflicts with ACL enforcement, approval gating, Terraform ownership, or the chosen stack, stop and surface the conflict clearly.
