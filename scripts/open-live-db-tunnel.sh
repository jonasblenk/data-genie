#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TFVARS="${ROOT_DIR}/infra/terraform/deployments/single_vm_cheapest/terraform.tfvars"
REMOTE_COMPOSE_FILE="/opt/data-genie/compose.yaml"
LOCAL_PORT="15432"
USE_IAP="false"

log() {
  printf '[open-live-db-tunnel] %s\n' "$1"
}

die() {
  printf 'Error: %s\n' "$1" >&2
  exit 1
}

usage() {
  cat <<'EOF'
Usage:
  ./scripts/open-live-db-tunnel.sh [options]

Options:
  --iap               Use IAP for the SSH connection.
  --local-port PORT   Local port for the Postgres tunnel. Default: 15432
  --project ID        GCP project ID. Defaults to terraform.tfvars.
  --zone ZONE         Compute Engine zone. Defaults to terraform.tfvars.
  --instance NAME     VM instance name. Defaults to data-genie-<environment>-app.
  -h, --help          Show this help message.

Environment overrides:
  PROJECT_ID
  ZONE
  INSTANCE_NAME
  LOCAL_PORT

This script:
  1. SSHes to the single-vm deployment.
  2. Prints the live Postgres password from /opt/data-genie/compose.yaml.
  3. Resolves the Postgres container IP on the VM.
  4. Opens a local SSH tunnel to that container on 127.0.0.1:<local-port>.

Example:
  ./scripts/open-live-db-tunnel.sh --iap
EOF
}

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    die "missing required command: $1"
  fi
}

port_is_available() {
  local port="$1"

  python3 - "$port" <<'PY'
from __future__ import annotations

import socket
import sys

port = int(sys.argv[1])

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError:
        raise SystemExit(1)

raise SystemExit(0)
PY
}

select_local_port() {
  local requested_port="$1"
  local candidate_port="$requested_port"

  while (( candidate_port <= requested_port + 20 )); do
    if port_is_available "${candidate_port}"; then
      printf '%s' "${candidate_port}"
      return 0
    fi
    ((candidate_port += 1))
  done

  die "could not find a free local port between ${requested_port} and $((requested_port + 20))"
}

read_tfvar() {
  local key="$1"

  if [[ ! -f "${TFVARS}" ]]; then
    return 0
  fi

  grep -E "^${key}[[:space:]]*=" "${TFVARS}" \
    | sed -E 's/^[^=]+= *"?([^"#]+)"?.*$/\1/' \
    | head -n 1 \
    | sed 's/[[:space:]]*$//'
}

build_gcloud_args() {
  GCLOUD_ARGS=(
    compute ssh "${INSTANCE_NAME}"
    --quiet
    --project "${PROJECT_ID}"
    --zone "${ZONE}"
    --ssh-flag=-oBatchMode=yes
    --ssh-flag=-oConnectTimeout=10
  )

  if [[ "${USE_IAP}" == "true" ]]; then
    GCLOUD_ARGS+=(--tunnel-through-iap)
  fi
}

run_remote_command() {
  local remote_command="$1"
  local escaped_remote_command
  local output

  printf -v escaped_remote_command '%q' "${remote_command}"
  output="$(gcloud "${GCLOUD_ARGS[@]}" --command "bash -lc ${escaped_remote_command}")"
  printf '%s' "${output//$'\r'/}"
}

get_remote_password() {
  run_remote_command "set -euo pipefail; sudo test -f '${REMOTE_COMPOSE_FILE}'; sudo grep -m1 '^ *POSTGRES_PASSWORD:' '${REMOTE_COMPOSE_FILE}' | sed -E 's/^[^:]+:[[:space:]]*//'"
}

get_remote_postgres_ip() {
  run_remote_command "set -euo pipefail; sudo test -f '${REMOTE_COMPOSE_FILE}'; container_id=\$(sudo docker compose -f '${REMOTE_COMPOSE_FILE}' ps -q postgres); [[ -n \"\${container_id}\" ]]; sudo docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' \"\${container_id}\""
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --iap)
      USE_IAP="true"
      shift
      ;;
    --local-port)
      [[ $# -ge 2 ]] || die "--local-port requires a value"
      LOCAL_PORT="$2"
      shift 2
      ;;
    --project)
      [[ $# -ge 2 ]] || die "--project requires a value"
      PROJECT_ID="$2"
      shift 2
      ;;
    --zone)
      [[ $# -ge 2 ]] || die "--zone requires a value"
      ZONE="$2"
      shift 2
      ;;
    --instance)
      [[ $# -ge 2 ]] || die "--instance requires a value"
      INSTANCE_NAME="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "unknown argument: $1"
      ;;
  esac
done

require_command gcloud
require_command grep
require_command sed
require_command python3

PROJECT_ID="${PROJECT_ID:-$(read_tfvar project_id)}"
ZONE="${ZONE:-$(read_tfvar zone)}"
ENVIRONMENT="$(read_tfvar environment)"
INSTANCE_NAME="${INSTANCE_NAME:-data-genie-${ENVIRONMENT:-single}-app}"

[[ -n "${PROJECT_ID}" ]] || die "project_id is required; set it in ${TFVARS} or pass --project"
[[ -n "${ZONE}" ]] || die "zone is required; set it in ${TFVARS} or pass --zone"
[[ "${LOCAL_PORT}" =~ ^[0-9]+$ ]] || die "local port must be numeric"

REQUESTED_LOCAL_PORT="${LOCAL_PORT}"
LOCAL_PORT="$(select_local_port "${LOCAL_PORT}")"

build_gcloud_args

log "Fetching live Postgres password from ${INSTANCE_NAME}."
DB_PASSWORD="$(get_remote_password)"
[[ -n "${DB_PASSWORD}" ]] || die "could not read Postgres password from ${REMOTE_COMPOSE_FILE}"

log "Resolving Postgres container IP on ${INSTANCE_NAME}."
POSTGRES_IP="$(get_remote_postgres_ip)"
[[ -n "${POSTGRES_IP}" ]] || die "could not resolve Postgres container IP"

printf 'DB password: %s\n' "${DB_PASSWORD}"
printf 'Tunnel: 127.0.0.1:%s -> %s:5432\n' "${LOCAL_PORT}" "${POSTGRES_IP}"
printf 'Connection string: postgresql://postgres:%s@127.0.0.1:%s/data_genie\n' "${DB_PASSWORD}" "${LOCAL_PORT}"

if [[ "${LOCAL_PORT}" != "${REQUESTED_LOCAL_PORT}" ]]; then
  log "Local port ${REQUESTED_LOCAL_PORT} is busy; using ${LOCAL_PORT} instead."
fi

log "Opening SSH tunnel. Press Ctrl+C to close it."
exec gcloud "${GCLOUD_ARGS[@]}" -- -o ExitOnForwardFailure=yes -N -L "${LOCAL_PORT}:${POSTGRES_IP}:5432"