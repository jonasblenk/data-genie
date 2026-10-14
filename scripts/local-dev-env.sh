#!/usr/bin/env bash

ROOT_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEFAULT_DB_URL="postgresql+psycopg://postgres:postgres@localhost:5432/data_genie"
ENV_FILE="$ROOT_DIR/.env"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

export DATA_GENIE_DATABASE_URL="${DATA_GENIE_DATABASE_URL:-$DEFAULT_DB_URL}"
export DATA_GENIE_AUTH_MODE="${DATA_GENIE_AUTH_MODE:-development}"
export DATA_GENIE_DEV_USER_EMAIL="${DATA_GENIE_DEV_USER_EMAIL:-}"
export VITE_DATA_GENIE_DEV_USER_EMAIL="${VITE_DATA_GENIE_DEV_USER_EMAIL:-$DATA_GENIE_DEV_USER_EMAIL}"
export DATA_GENIE_ENABLE_DEV_ACTOR="${DATA_GENIE_ENABLE_DEV_ACTOR:-false}"
export VITE_DATA_GENIE_ENABLE_DEV_ACTOR="${VITE_DATA_GENIE_ENABLE_DEV_ACTOR:-$DATA_GENIE_ENABLE_DEV_ACTOR}"
export VITE_API_BASE_URL="${VITE_API_BASE_URL:-http://localhost:8000}"
export DATA_GENIE_LOG_LEVEL="${DATA_GENIE_LOG_LEVEL:-INFO}"
