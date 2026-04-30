<p align="center">
  <img src="apps/web/public/data-genie-dark.svg" alt="Data Genie logo" width="112" />
</p>

<h1 align="center">Data Genie</h1>

<p align="center">
  Internal AI copilot for source-grounded chat, connector ingestion, ACL-aware retrieval, and approval-gated actions.
</p>

<p align="center">
  <strong>Jira</strong> · <strong>Google Drive</strong> · <strong>FastAPI</strong> · <strong>React</strong> · <strong>Postgres + pgvector</strong> · <strong>GCP</strong>
</p>

Data Genie is an internal AI copilot for company knowledge and operational work. It combines multi-provider chat, ACL-aware retrieval, source citations, connector ingestion, and approval-gated connector actions in a single web application.

The current product is aimed at a single-tenant deployment for a small to mid-sized team. The first supported sources are Jira and Google Drive, with Google Drive and Jira ingestion feeding a Postgres + pgvector retrieval layer and Jira write actions guarded by explicit user approval.

## What is in this repo

- `apps/web` - Vite, React, TanStack Router, shadcn/ui, Tailwind CSS web app
- `apps/api` - FastAPI service for auth, chat, retrieval, approvals, connectors, and admin APIs
- `apps/worker` - background sync processing, source ingestion, parsing, embeddings, and worker drain APIs
- `packages/data_genie_plugin_base` - shared plugin contracts, registries, and loaders
- `packages/data_genie_plugin_jira` - Jira plugin behavior for API and worker runtimes
- `packages/data_genie_plugin_google_drive` - Google Drive plugin behavior for API and worker runtimes
- `packages/shared` - shared TypeScript contracts and constants
- `packages/python_shared` - shared Python helpers
- `infra/terraform` - infrastructure definitions for deployment
- `docs` - setup and deployment guides

## Current Capabilities

- Locale-aware web UI with English and German copy
- Light and dark mode across the current web surfaces
- Development auth plus OIDC bearer-token verification foundations
- Connector management for Jira and Google Drive
- Scheduled and manually triggered incremental sync jobs
- Google Drive and Jira ingestion through plugin-owned source logic
- ACL-filtered retrieval with citations
- Chat preview with grounded answers and provider metadata
- OpenAI and Anthropic chat provider adapters
- Inline approval flow for Jira comment actions
- Worker HTTP drain endpoint and admin operations surface
- Terraform-backed deployment path for a low-cost single-VM GCP environment

## Stack

- Frontend: Vite, React, TanStack Router, TypeScript, shadcn/ui, Tailwind CSS
- API: FastAPI, SQLAlchemy, Alembic, Python
- Worker and retrieval: Python, LlamaIndex, pgvector
- Data: PostgreSQL, Redis-ready architecture, Google Cloud Storage-ready artifact storage
- Infrastructure: Docker, Terraform, GCP
- Tooling: pnpm workspace, uv workspace, Pyright, Vitest, pytest

## Requirements

- Node.js compatible with the workspace lockfile
- `pnpm`
- Python 3.12+
- `uv`
- Docker with Docker Compose
- Terraform, only for infrastructure work

## Local Development

Install dependencies, start Postgres, run API migrations, and launch the web app, API, and worker HTTP service:

```bash
pnpm dev:local
```

The default local services are:

- Web: `http://localhost:5173`
- API: `http://localhost:8000`
- Worker HTTP service: `http://localhost:8080`
- Postgres: `localhost:5432`

For a setup-only bootstrap:

```bash
pnpm dev:local:setup
```

For the runtime-served web path that is closer to deployment:

```bash
pnpm dev:local:runtime
```

Useful individual commands:

```bash
pnpm dev:db
pnpm db:upgrade:api
pnpm dev:web
pnpm dev:api
pnpm dev:worker:server
pnpm dev:sync-once
pnpm dev:worker:drain
```

Local defaults are loaded by `scripts/local-dev.sh`. A root `.env` file can override values such as:

```bash
DATA_GENIE_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/data_genie
DATA_GENIE_AUTH_MODE=development
DATA_GENIE_DEV_USER_EMAIL=alex@example.com
VITE_API_BASE_URL=http://localhost:8000
DATA_GENIE_WORKER_BASE_URL=http://localhost:8080
```

## Verification

Run the full local verification path:

```bash
pnpm ci:verify
```

Common focused checks:

```bash
pnpm lint:web
pnpm typecheck:web
pnpm typecheck:py
pnpm test:web:ui
pnpm test:web:server
pnpm test:plugins
pnpm test:api
pnpm test:worker
```

`test:web:server` starts local HTTP services and needs permission to bind local ports.

## Connector Setup

Google Drive service-account setup is documented in:

- [docs/google-drive-service-account-setup.md](docs/google-drive-service-account-setup.md)

Connector-specific behavior should live in the corresponding plugin package. Avoid adding new Jira or Google Drive branches directly to the app layers when the behavior belongs in a plugin.

## Deployment

The current deployment guide is:

- [docs/deploy-single-vm-cheapest-gcp.md](docs/deploy-single-vm-cheapest-gcp.md)

The single-VM stack provisions a Docker Compose runtime on GCP with web, API, worker HTTP, worker loop, Postgres with pgvector, and Caddy. Image build helpers are available at the repo root:

```bash
pnpm build:image:web
pnpm build:image:api
pnpm build:image:worker
```

Terraform changes should stay under `infra/terraform`.

## Architecture Notes

Data Genie keeps source-of-truth state in Postgres: connectors, sync jobs, source documents, chunks, chat state, approvals, principals, ACLs, and audit events. LlamaIndex is used as orchestration, not as the canonical system of record.

Retrieval must enforce source-derived ACLs and return citations for user-facing grounded answers. Connector write actions must require explicit user approval before execution and should be audited.

Plugin runtime contracts live in `packages/data_genie_plugin_base`; source-specific behavior belongs in `packages/data_genie_plugin_jira` or `packages/data_genie_plugin_google_drive`.

## License

This project is proprietary software. See [LICENSE](LICENSE).
