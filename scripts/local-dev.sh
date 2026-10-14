#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEFAULT_DB_URL="postgresql+psycopg://postgres:postgres@localhost:5432/data_genie"
COMPOSE_FILE="$ROOT_DIR/compose.yaml"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/local-dev-env.sh"

usage() {
  cat <<'EOF'
Usage:
  ./scripts/local-dev.sh [up]
  ./scripts/local-dev.sh setup
  ./scripts/local-dev.sh runtime

Commands:
  up         Install dependencies, start the local Postgres container, run API migrations,
             and start the API and Vite web app together. This is the default.
  setup      Install dependencies, start the local Postgres container, and run API migrations.
  runtime    Install dependencies, start the local Postgres container, run API migrations,
             and start the API and runtime-served web app together.

Environment overrides:
  .env values are loaded automatically from the repo root before defaults are applied.
  DATA_GENIE_DATABASE_URL   Defaults to postgresql+psycopg://postgres:postgres@localhost:5432/data_genie
  DATA_GENIE_AUTH_MODE      Defaults to development
  DATA_GENIE_DEV_USER_EMAIL Optional development fallback user email for local chat
  VITE_API_BASE_URL         Defaults to http://localhost:8000
  DATA_GENIE_LOG_LEVEL      Defaults to DEBUG
EOF
}

log() {
  printf '[local-dev] %s\n' "$1"
}

compose() {
  docker compose -f "$COMPOSE_FILE" "$@"
}

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    printf 'Missing required command: %s\n' "$1" >&2
    exit 1
  fi
}

ensure_prerequisites() {
  require_command bash
  require_command pnpm
  require_command uv
  require_command python3
  require_command docker
}

install_dependencies() {
  log "Installing workspace dependencies with pnpm."
  (
    cd "$ROOT_DIR"
    pnpm install
  )

  log "Syncing Python environments with uv."
  (
    cd "$ROOT_DIR"
    uv sync --all-packages --dev
  )
}

ensure_compose_available() {
  if ! docker compose version >/dev/null 2>&1; then
    printf 'Missing required command: docker compose\n' >&2
    exit 1
  fi
}

get_database_name() {
  python3 <<'PY'
from __future__ import annotations

import os
from urllib.parse import urlparse

database_url = os.environ["DATA_GENIE_DATABASE_URL"]
if database_url.startswith("postgresql+psycopg://"):
    database_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)

parsed = urlparse(database_url)
database_name = parsed.path.lstrip("/")
if not database_name:
    raise SystemExit("DATA_GENIE_DATABASE_URL must include a database name.")

print(database_name)
PY
}

database_exists() {
  local db_name="$1"

  (
    cd "$ROOT_DIR"
    compose exec -T postgres psql -U postgres -d postgres -Atqc \
      "SELECT 1 FROM pg_database WHERE datname = '$db_name';"
  ) | grep -q '^1$'
}

ensure_database() {
  local attempt
  local db_name

  ensure_compose_available
  db_name="$(get_database_name)"
  log "Starting local Postgres container."
  (
    cd "$ROOT_DIR"
    compose up -d postgres
  )

  log "Waiting for Postgres to accept connections."
  for attempt in $(seq 1 30); do
    if (
      cd "$ROOT_DIR"
      compose exec -T postgres pg_isready -U postgres -d data_genie >/dev/null 2>&1
    ); then
      log "Postgres is ready on localhost:5432."
      break
    fi
    sleep 1
  done

  if ! (
    cd "$ROOT_DIR"
    compose exec -T postgres pg_isready -U postgres -d data_genie >/dev/null 2>&1
  ); then
    printf 'Postgres did not become ready in time.\n' >&2
    exit 1
  fi

  if database_exists "$db_name"; then
    log "Database '$db_name' already exists."
    return
  fi

  log "Creating database '$db_name' inside the local Postgres container."
  (
    cd "$ROOT_DIR"
    compose exec -T postgres psql -U postgres -d postgres -v ON_ERROR_STOP=1 \
      -c "CREATE DATABASE \"$db_name\";"
  )
}

run_api_migrations() {
  log "Running API migrations."
  (
    cd "$ROOT_DIR"
    pnpm db:upgrade:api
  )
}





start_stack() {
  local web_command="$1"
  local web_label="$2"
  open_terminal_window() {
    local title="$1"
    local shell_script="$2"

    if command -v gnome-terminal >/dev/null 2>&1; then
      gnome-terminal --title="$title" -- bash -lc "$shell_script"
      return
    fi

    if command -v x-terminal-emulator >/dev/null 2>&1; then
      x-terminal-emulator -T "$title" -e bash -lc "$shell_script"
      return
    fi

    printf 'Unable to find a terminal emulator for %s.\n' "$title" >&2
    exit 1
  }

  build_supervised_service_script() {
    local service_name="$1"
    local command="$2"

    cat <<EOF
cd '$ROOT_DIR'
trap 'exit 0' INT TERM
while true; do
  $command
  exit_code=\$?
  printf '[local-dev] %s exited with code %s. Restarting in 1s.\n' '$service_name' "\$exit_code"
  sleep 1
done
EOF
  }

  log "Starting API on http://localhost:8000."
  open_terminal_window \
    "Data Genie API" \
    "$(build_supervised_service_script "API dev server" "pnpm dev:api")"

  log "Starting web app on http://localhost:3000."
  open_terminal_window \
    "Data Genie Web" \
    "$(build_supervised_service_script "$web_label" "$web_command")"

  cat <<EOF

[local-dev] Stack is starting.
[local-dev] Web:    http://localhost:3000
[local-dev] API:    http://localhost:8000/api/health
[local-dev] DB:     docker compose ps

EOF
}

main() {
  local command="${1:-up}"

  case "$command" in
    -h|--help|help)
      usage
      ;;
    setup)
      ensure_prerequisites
      install_dependencies
      ensure_database
      run_api_migrations
      ;;
    runtime)
      ensure_prerequisites
      install_dependencies
      ensure_database
      run_api_migrations
      start_stack "pnpm build:web && PORT=3000 pnpm start:web" "Web runtime server"
      ;;
    up)
      ensure_prerequisites
      install_dependencies
      ensure_database
      run_api_migrations
      start_stack "pnpm dev:web" "Web dev server"
      ;;
    *)
      printf 'Unknown command: %s\n\n' "$command" >&2
      usage >&2
      exit 1
      ;;
  esac
}

main "$@"
