#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PUBLISH_SCRIPT="${ROOT_DIR}/scripts/publish-single-vm-images.sh"
TFVARS="${ROOT_DIR}/infra/terraform/deployments/single_vm_cheapest/terraform.tfvars"

log() {
  printf '[deploy-single-vm-images] %s\n' "$1"
}

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    printf 'Missing required command: %s\n' "$1" >&2
    exit 1
  fi
}

read_tfvar() {
  local key="$1"
  local value

  value="$(grep -E "^${key}[[:space:]]*=" "${TFVARS}" | sed -E 's/^[^=]+= *"?([^"#]+)"?.*$/\1/' | head -n 1 | sed 's/[[:space:]]*$//')"
  printf '%s' "${value}"
}

deploy_to_vm() {
  local version="$1"
  local project_id="$2"
  local region="$3"
  local zone="$4"
  local environment="$5"
  local instance_name="$6"
  local repository="$7"
  local registry_host="${region}-docker.pkg.dev"
  local image_prefix="${registry_host}/${project_id}/${repository}"
  local web_image="${image_prefix}/data-genie-web:${version}"
  local api_image="${image_prefix}/data-genie-api:${version}"
  local worker_image="${image_prefix}/data-genie-worker:${version}"
  local remote_script

  remote_script="$(cat <<EOF
set -euo pipefail

wait_for_postgres() {
  for _ in \$(seq 1 60); do
    if sudo docker compose -f compose.yaml -f compose.secrets.yaml exec -T postgres \
      pg_isready -U postgres -d data_genie >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  echo "Postgres did not become ready in time" >&2
  exit 1
}

sudo test -f /opt/data-genie/compose.yaml
sudo test -f /opt/data-genie/compose.secrets.yaml

sudo sed -i \
  -e "s|image: .*data-genie-web:[^[:space:]]*|image: ${web_image}|" \
  -e "s|image: .*data-genie-api:[^[:space:]]*|image: ${api_image}|" \
  -e "s|image: .*data-genie-worker:[^[:space:]]*|image: ${worker_image}|" \
  /opt/data-genie/compose.yaml

sudo gcloud auth configure-docker ${registry_host} --quiet

cd /opt/data-genie
sudo docker compose -f compose.yaml -f compose.secrets.yaml pull api worker_http worker_loop web
sudo docker compose -f compose.yaml -f compose.secrets.yaml up -d postgres

wait_for_postgres

sudo docker compose -f compose.yaml -f compose.secrets.yaml run --rm api alembic upgrade head
sudo docker compose -f compose.yaml -f compose.secrets.yaml up -d api worker_http worker_loop web caddy
EOF
)"

  log "Deploying ${version} to ${instance_name} in ${zone}."
  gcloud compute ssh "${instance_name}" \
    --project "${project_id}" \
    --zone "${zone}" \
    --command "bash -lc $(printf '%q' "${remote_script}")"
}

usage() {
  cat <<'EOF'
Usage:
  ./scripts/deploy-single-vm-images.sh [patch|minor|major]

Arguments:
  patch   (default) Increment patch version: 0.0.1 -> 0.0.2
  minor   Increment minor version:           0.1.3 -> 0.2.0
  major   Increment major version:           1.2.3 -> 2.0.0

Steps performed:
  1. Read current version from terraform.tfvars
  2. Bump the requested version component
  3. Update TAG default in publish-single-vm-images.sh
  4. Update image_tag in terraform.tfvars
  5. Run publish-single-vm-images.sh to build and push Docker images
  6. SSH to the existing VM, update /opt/data-genie/compose.yaml, pull the new images, run migrations, and restart the stack
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

BUMP="${1:-patch}"
if [[ "${BUMP}" != "patch" && "${BUMP}" != "minor" && "${BUMP}" != "major" ]]; then
  printf 'Error: argument must be patch, minor, or major (got "%s").\n\n' "${BUMP}" >&2
  usage >&2
  exit 1
fi

require_command docker
require_command gcloud
require_command sed

# Read current version from terraform.tfvars
CURRENT_VERSION="$(grep -E '^image_tag\s*=' "${TFVARS}" | sed 's/.*"\(.*\)".*/\1/')"
if [[ -z "${CURRENT_VERSION}" ]]; then
  printf 'Error: could not read image_tag from %s\n' "${TFVARS}" >&2
  exit 1
fi

IFS='.' read -r V_MAJOR V_MINOR V_PATCH <<< "${CURRENT_VERSION}"
V_MAJOR="${V_MAJOR:-0}"
V_MINOR="${V_MINOR:-0}"
V_PATCH="${V_PATCH:-0}"

case "${BUMP}" in
  major) V_MAJOR=$(( V_MAJOR + 1 )); V_MINOR=0; V_PATCH=0 ;;
  minor) V_MINOR=$(( V_MINOR + 1 )); V_PATCH=0 ;;
  patch) V_PATCH=$(( V_PATCH + 1 )) ;;
esac

VERSION="${V_MAJOR}.${V_MINOR}.${V_PATCH}"
log "Bumping ${BUMP}: ${CURRENT_VERSION} -> ${VERSION}."

# 1. Update TAG in publish script
log "Updating TAG in ${PUBLISH_SCRIPT} to ${VERSION}."
sed -i "s/^TAG=\"[^\"]*\"/TAG=\"${VERSION}\"/" "${PUBLISH_SCRIPT}"

# 2. Update image_tag in terraform.tfvars
log "Updating image_tag in ${TFVARS} to ${VERSION}."
sed -i "s/^image_tag *= *\"[^\"]*\"/image_tag = \"${VERSION}\"/" "${TFVARS}"

# 3. Build and push Docker images
log "Running publish-single-vm-images.sh."
TAG="${VERSION}" bash "${PUBLISH_SCRIPT}"

PROJECT_ID="${PROJECT_ID:-$(read_tfvar project_id)}"
REGION="${REGION:-$(read_tfvar region)}"
ZONE="${ZONE:-$(read_tfvar zone)}"
ENVIRONMENT="${ENVIRONMENT:-$(read_tfvar environment)}"
REPOSITORY="${REPOSITORY:-data-genie-${ENVIRONMENT}}"
INSTANCE_NAME="${INSTANCE_NAME:-data-genie-${ENVIRONMENT}-app}"

if [[ -z "${PROJECT_ID}" || -z "${REGION}" || -z "${ZONE}" || -z "${ENVIRONMENT}" ]]; then
  printf 'Error: missing deployment metadata from %s or environment overrides.\n' "${TFVARS}" >&2
  exit 1
fi

deploy_to_vm "${VERSION}" "${PROJECT_ID}" "${REGION}" "${ZONE}" "${ENVIRONMENT}" "${INSTANCE_NAME}" "${REPOSITORY}"

log "Deploy complete for version ${VERSION}."
