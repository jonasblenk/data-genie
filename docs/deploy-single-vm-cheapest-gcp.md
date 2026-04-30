# Deploy `single_vm_cheapest` to GCP

This guide explains how to deploy Data Genie using the lowest-cost GCP Terraform stack in `infra/terraform/deployments/single_vm_cheapest`.

That stack provisions:

- one Compute Engine VM
- one Artifact Registry repository
- one service account for the VM
- required APIs for Compute Engine, Artifact Registry, and Secret Manager
- a Docker Compose runtime with:
  - `web`
  - `api`
  - `worker_http`
  - `worker_loop`
  - `postgres` with `pgvector`
  - `caddy` on port `80`

The VM bootstraps itself by installing Docker and `gcloud`, writing the Compose file, pulling images, applying database migrations, and starting the app.

## What you need first

Before you run Terraform, make sure you have:

- a GCP project with billing enabled
- `gcloud` authenticated to that project
- Terraform `>= 1.14.0`
- Docker installed locally
- permission to enable APIs, create IAM resources, and create Artifact Registry repositories

If you plan to use Secret Manager mappings, create those secrets first as well. In the current runtime model, these mappings are mainly for bootstrap, auth, and infra env vars. LLM providers, embeddings, and connector runtime values are stored in the database by default unless you explicitly save an `env:VAR_NAME` reference in admin settings or connector config.

## Configure GCP access

Set your project and authenticate:

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
```

If you are using a different region or zone, decide that before applying Terraform. The default region is `europe-west1` and the default zone is `europe-west1-b`.

## Prepare Terraform variables

Copy the example vars file:

```bash
cd infra/terraform/deployments/single_vm_cheapest
cp terraform.tfvars.example terraform.tfvars
```

Then edit `terraform.tfvars` and set at least:

- `project_id`
- `dev_user_email` if you want the development auth fallback to recognize your account

The most important settings are:

- `image_tag`: the container tag to deploy
- `auth_mode`: defaults to `development`
- `secret_manager_env_vars`: optional map from container environment variable names to Secret Manager secret IDs for bootstrap/auth values and any explicit `env:VAR_NAME` runtime references you choose to persist

Example:

```hcl
project_id = "my-gcp-project"
region     = "europe-west1"
zone       = "europe-west1-b"
environment = "single"
image_tag   = "latest"

secret_manager_env_vars = {
  DATA_GENIE_AUTH_SESSION_SECRET = "data-genie-auth-session-secret"
}
```

## Build and push images

The VM expects image tags to already exist in the Artifact Registry repository Terraform creates.

The repository name is derived from the environment:

- `data-genie-single`

The images it pulls are:

- `data-genie-web`
- `data-genie-api`
- `data-genie-worker`

Build and push each image to the registry using the same tag you set in Terraform.

Example flow:

```bash
export PROJECT_ID=YOUR_PROJECT_ID
export REGION=europe-west1
export TAG=latest

gcloud auth configure-docker ${REGION}-docker.pkg.dev

docker build -f apps/web/Dockerfile -t ${REGION}-docker.pkg.dev/${PROJECT_ID}/data-genie-single/data-genie-web:${TAG} .
docker build -f apps/api/Dockerfile -t ${REGION}-docker.pkg.dev/${PROJECT_ID}/data-genie-single/data-genie-api:${TAG} .
docker build -f apps/worker/Dockerfile -t ${REGION}-docker.pkg.dev/${PROJECT_ID}/data-genie-single/data-genie-worker:${TAG} .

docker push ${REGION}-docker.pkg.dev/${PROJECT_ID}/data-genie-single/data-genie-web:${TAG}
docker push ${REGION}-docker.pkg.dev/${PROJECT_ID}/data-genie-single/data-genie-api:${TAG}
docker push ${REGION}-docker.pkg.dev/${PROJECT_ID}/data-genie-single/data-genie-worker:${TAG}
```

If you already use a build pipeline, just make sure it publishes those three images with the tag Terraform is configured to deploy.

## Apply Terraform

Run Terraform from the deployment directory:

```bash
terraform init
terraform plan
terraform apply
```

After apply, Terraform outputs:

- `artifact_registry_repository`
- `instance_name`
- `instance_zone`
- `instance_public_ip`
- `app_url`

The application should be reachable at the `app_url` output, usually over plain HTTP on port `80`.

## What the VM does on first boot

The startup script on the VM:

1. installs Docker if needed
2. installs `gcloud` if needed
3. writes the Compose file to `/opt/data-genie/compose.yaml`
4. writes a Caddy reverse proxy config to `/opt/data-genie/Caddyfile`
5. fetches any mapped Secret Manager secrets and injects them into the Compose override file
6. authenticates Docker to Artifact Registry
7. pulls the container images
8. starts Postgres
9. runs `alembic upgrade head`
10. starts the full stack

That means the first boot can take a few minutes.

## Secret Manager mapping

`secret_manager_env_vars` lets you map runtime environment variable names to Secret Manager secret IDs.

Use this primarily for bootstrap/auth values such as session secrets or OAuth client secrets. If you intentionally save an `env:VAR_NAME` reference in an admin-managed runtime setting or connector, you must also inject that exact `VAR_NAME` here so the containers can resolve it at runtime.

Example:

```hcl
secret_manager_env_vars = {
  DATA_GENIE_AUTH_SESSION_SECRET = "data-genie-auth-session-secret"
}
```

At startup, the VM reads each secret with:

```bash
gcloud secrets versions access latest --secret=SECRET_ID
```

The value is then injected into all of these services:

- `api`
- `worker_http`
- `worker_loop`
- `web`

Important:

- the secrets must already exist in Secret Manager
- the VM service account needs `roles/secretmanager.secretAccessor`
- by default, do not treat provider API keys, embedding settings, or connector credentials as required env vars; add them here only when the database stores an explicit `env:VAR_NAME` reference for that field

## Networking and access

By default, the deployment opens port `80` to `0.0.0.0/0`.

If you want to restrict access, set `web_source_ranges` in `terraform.tfvars` to your allowed CIDRs.

The Terraform stack uses:

- the default VPC network unless you override `network`
- a public external IP on the VM
- Caddy as the reverse proxy

## Updating the deployment

To roll out a new image set:

1. run `./scripts/deploy-single-vm-images.sh [patch|minor|major]`

The deploy script will:

- bump `image_tag` in `terraform.tfvars`
- build and push a new image set to Artifact Registry
- rewrite the image references in `/opt/data-genie/compose.yaml`
- pull the new images
- run `alembic upgrade head`
- restart the running stack with Docker Compose

Terraform is still the right tool for infrastructure changes, bootstrap changes, or anything that needs to rewrite the VM startup script. It is no longer required for normal image-only rollouts.

## Troubleshooting

If the app does not come up:

- check that the images exist in Artifact Registry under the exact tag Terraform expects
- verify the VM service account has:
  - `roles/artifactregistry.reader`
  - `roles/secretmanager.secretAccessor`
- confirm the required APIs are enabled:
  - `artifactregistry.googleapis.com`
  - `compute.googleapis.com`
  - `secretmanager.googleapis.com`
- inspect VM startup logs in the GCP Console

If migrations fail:

- confirm the API container can reach Postgres
- check the database image and the app image are from the same release tag
- verify any required secrets were present when the VM booted

## Tear down

To remove the stack:

```bash
terraform destroy
```

This removes the VM and related Terraform-managed resources. If you want to keep container images or secrets, manage those separately.
