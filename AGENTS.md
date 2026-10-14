# Data Genie agent guide

Data Genie is a web chatbot built with Vite, React, TanStack Router, TypeScript,
shadcn/ui, Tailwind CSS, FastAPI, Python, PostgreSQL, and Terraform.

- Preserve the existing design, login, sidebar, provider/model options, web-search toggle,
  authenticated chat history, user administration, themes, and locale controls.
- All user-facing copy must support German and English through the i18n dictionaries.
- Keep frontend code in `apps/web`, APIs in `apps/api`, and generic shared contracts in `packages`.
- Keep provider credentials server-side and model settings in Postgres.
- Preserve Google SSO/OIDC, account ownership checks, and session persistence.
- The product no longer includes company-data RAG, ingestion, indexed search, connectors,
  connector actions/approvals, embeddings, or sync workers. Do not reintroduce them without a new request.
- Historical migrations and old chat metadata columns remain for existing database compatibility.
  Do not delete existing accounts or chats when cleaning up old metadata.
- Manage GCP infrastructure only with Terraform. Do not apply infrastructure changes without authorization.
- Use `pnpm ci:verify` for cross-app verification.
