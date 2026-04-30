#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PROJECT_ID="${PROJECT_ID:-data-genie-dev-490710}"
REGION="${REGION:-europe-west1}"
REPOSITORY="${REPOSITORY:-data-genie-single}"
TAG="0.0.16"

usage() {
  cat <<'EOF'
Usage:
  ./scripts/publish-single-vm-images.sh

Environment overrides:
  PROJECT_ID   GCP project ID. Defaults to data-genie-dev-490710
  REGION       Artifact Registry region. Defaults to europe-west1
  REPOSITORY   Artifact Registry repository. Defaults to data-genie-single
  TAG          Image tag to build and push. Defaults to 0.02
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    printf 'Missing required command: %s\n' "$1" >&2
    exit 1
  fi
}

log() {
  printf '[publish-single-vm-images] %s\n' "$1"
}

require_command docker
require_command gcloud

REGISTRY_HOST="${REGION}-docker.pkg.dev"
IMAGE_PREFIX="${REGISTRY_HOST}/${PROJECT_ID}/${REPOSITORY}"

log "Configuring Docker authentication for ${REGISTRY_HOST}."
gcloud auth configure-docker "${REGISTRY_HOST}" --quiet

build_and_push() {
  local image_name="$1"
  local dockerfile="$2"
  local image_ref="${IMAGE_PREFIX}/${image_name}:${TAG}"
  local cache_ref="${IMAGE_PREFIX}/${image_name}:cache"
  local -a build_args

  log "Building and pushing ${image_ref} (registry cache: ${cache_ref})."

  build_args=(
    --push
    --platform linux/amd64
    --cache-to "type=registry,ref=${cache_ref},mode=max"
    -f "${ROOT_DIR}/${dockerfile}"
    -t "${image_ref}"
  )

  if docker manifest inspect "${cache_ref}" >/dev/null 2>&1; then
    build_args+=(--cache-from "type=registry,ref=${cache_ref}")
  else
    log "No remote cache found for ${cache_ref}; building without --cache-from."
  fi

  docker buildx build "${build_args[@]}" "${ROOT_DIR}"
}

declare -a job_pids=()
declare -a job_names=()

start_build_job() {
  local image_name="$1"
  local dockerfile="$2"

  build_and_push "${image_name}" "${dockerfile}" &
  job_pids+=("$!")
  job_names+=("${image_name}")
}

wait_for_build_jobs() {
  local index
  local status=0

  for index in "${!job_pids[@]}"; do
    if ! wait "${job_pids[${index}]}"; then
      printf '[publish-single-vm-images] Build failed for %s\n' "${job_names[${index}]}" >&2
      status=1
    fi
  done

  return "${status}"
}

start_build_job "data-genie-web" "apps/web/Dockerfile"
start_build_job "data-genie-api" "apps/api/Dockerfile"
start_build_job "data-genie-worker" "apps/worker/Dockerfile"

wait_for_build_jobs

log "Done."
