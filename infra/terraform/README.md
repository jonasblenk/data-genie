## Terraform Layout

Terraform is split by deployment variant under `infra/terraform/deployments`.

- `deployments/cloud_run`: the existing multi-environment Cloud Run deployment shape
- `deployments/single_vm_cheapest`: the lowest-cost single-environment GCP deployment shape
- `modules`: shared Terraform modules reused by deployment variants

### Cloud Run deployment

Environment stacks live under:

- `infra/terraform/deployments/cloud_run/dev`
- `infra/terraform/deployments/cloud_run/staging`
- `infra/terraform/deployments/cloud_run/prod`

### Cheapest single-environment deployment

The lowest-cost variant lives under:

- `infra/terraform/deployments/single_vm_cheapest`

It provisions one small Compute Engine VM and runs the app with Docker Compose:

- `web`
- `api`
- `worker_http`
- `worker_loop`
- `postgres` with `pgvector`
- `caddy` as a simple reverse proxy on port `80`

Images are expected to be built and pushed to the created Artifact Registry repository before apply or before the instance finishes bootstrapping.
