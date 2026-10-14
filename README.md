# Data Genie

A web chatbot with the existing login, conversation history, provider/model options,
optional provider web search, user administration, German/English, and light/dark themes.

The frontend uses Vite, React, TanStack Router, TypeScript, shadcn/ui, and Tailwind.
The FastAPI backend stores accounts, chats, model settings, and audit events in PostgreSQL.

## Local development

Requires Node.js 22, pnpm 10.33, uv, Python 3.12, and Docker Compose.

```sh
cp .env.example .env
pnpm dev:local:setup
pnpm dev:local
```

The existing `.env` and Google SSO/OIDC configuration still work. Configure the login
provider in `.env`. For local development, the existing development actor controls remain available.
The web app runs at http://localhost:3000 and the API at http://localhost:8000.
Use the existing admin provider page to configure credentials, allowed models, the default
model, and whether users can choose their model.

`pnpm dev:local:runtime` starts the built web server with the API and database.
`pnpm ci:verify` runs lint, builds, type checks, UI/runtime smoke tests, and API tests.

## Database compatibility

The original migrations remain so existing databases, accounts, settings, and conversations
continue to work. Old company-data metadata is ignored when opening chats. There are no
connector, retrieval, ingestion, embedding, or sync APIs or workers in the app.
Historical source tables are left unused. No existing database data is deleted automatically.

Deployment image commands and Terraform configurations remain under `infra/terraform`.
