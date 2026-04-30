import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import net from "node:net";
import { spawn } from "node:child_process";
import test from "node:test";

const appDir = dirname(fileURLToPath(import.meta.url));
const serverPath = resolve(appDir, "server.mjs");
const repoRoot = resolve(appDir, "..", "..");

async function getFreePort() {
  return await new Promise((resolvePort, reject) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      if (address == null || typeof address === "string") {
        reject(new Error("Failed to allocate test port."));
        return;
      }
      server.close((error) => {
        if (error) {
          reject(error);
          return;
        }
        resolvePort(address.port);
      });
    });
    server.on("error", reject);
  });
}

async function waitForHealth(baseUrl) {
  let lastError = null;
  for (let attempt = 0; attempt < 40; attempt += 1) {
    try {
      const response = await fetch(`${baseUrl}/health`);
      if (response.ok) {
        return;
      }
      lastError = new Error(`Unexpected health status ${response.status}.`);
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolveTimer) => setTimeout(resolveTimer, 100));
  }
  throw lastError ?? new Error("Web runtime server did not become healthy.");
}

async function waitForJson(url) {
  let lastError = null;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      const response = await fetch(url);
      if (response.ok) {
        return await response.json();
      }
      lastError = new Error(`Unexpected status ${response.status} for ${url}.`);
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolveTimer) => setTimeout(resolveTimer, 100));
  }
  throw lastError ?? new Error(`Service at ${url} did not become ready.`);
}

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

async function waitForChildExit(child) {
  if (child.exitCode !== null || child.signalCode !== null) {
    return;
  }
  await new Promise((resolveExit) => child.once("exit", () => resolveExit()));
}

async function startServer({ apiBaseUrl, devUserEmail = "", devActorEnabled = false }) {
  const workdir = mkdtempSync(join(tmpdir(), "data-genie-web-runtime-"));
  mkdirSync(join(workdir, "dist", "assets"), { recursive: true });
  writeFileSync(
    join(workdir, "dist", "index.html"),
    "<!doctype html><html><body><div id=\"root\">runtime shell</div></body></html>",
  );
  writeFileSync(join(workdir, "dist", "assets", "app.js"), "console.log('runtime asset');\n");

  const port = await getFreePort();
  const child = spawn(process.execPath, [serverPath], {
    cwd: workdir,
    env: {
      ...process.env,
      HOST: "127.0.0.1",
      PORT: String(port),
      VITE_API_BASE_URL: apiBaseUrl,
      DATA_GENIE_DEV_USER_EMAIL: devUserEmail,
      DATA_GENIE_ENABLE_DEV_ACTOR: devActorEnabled ? "true" : "false",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  const baseUrl = `http://127.0.0.1:${port}`;
  try {
    await waitForHealth(baseUrl);
  } catch (error) {
    child.kill("SIGTERM");
    await waitForChildExit(child);
    rmSync(workdir, { recursive: true, force: true });
    throw error;
  }

  return {
    baseUrl,
    async stop() {
      child.kill("SIGTERM");
      await waitForChildExit(child);
      rmSync(workdir, { recursive: true, force: true });
    },
  };
}

async function startUvicornService({ appDirectory, appImportPath, port, healthPath, extraEnv = {} }) {
  const child = spawn(
    "uv",
    ["run", "--directory", appDirectory, "uvicorn", appImportPath, "--host", "127.0.0.1", "--port", String(port)],
    {
      cwd: repoRoot,
      env: { ...process.env, ...extraEnv },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  let stdout = "";
  let stderr = "";
  child.stdout.on("data", (chunk) => {
    stdout += chunk.toString();
  });
  child.stderr.on("data", (chunk) => {
    stderr += chunk.toString();
  });

  const baseUrl = `http://127.0.0.1:${port}`;
  try {
    await waitForJson(`${baseUrl}${healthPath}`);
  } catch (error) {
    child.kill("SIGTERM");
    await waitForChildExit(child);
    const details = [stdout.trim(), stderr.trim()].filter(Boolean).join("\n");
    if (details.length > 0) {
      throw new Error(`Failed to start ${appImportPath} on port ${port}.\n${details}`, { cause: error });
    }
    throw error;
  }

  return {
    baseUrl,
    async stop() {
      child.kill("SIGTERM");
      await waitForChildExit(child);
    },
  };
}

async function startWorkerTestService({ port, sharedSecret }) {
  const moduleDir = mkdtempSync(join(tmpdir(), "data-genie-worker-runtime-"));
  const modulePath = join(moduleDir, "test_worker_runtime.py");
  writeFileSync(
    modulePath,
    [
      "from app.processor import SyncProcessor",
      "from app.server import app, get_processor_factory",
      "from tests.in_memory_repository import InMemorySyncRepository",
      "",
      "repository = InMemorySyncRepository()",
      "processor = SyncProcessor(repository)",
      "app.dependency_overrides[get_processor_factory] = lambda: (lambda: processor)",
      "",
    ].join("\n"),
  );

  const existingPythonPath = process.env.PYTHONPATH;
  const pythonPath = existingPythonPath ? `${moduleDir}:${existingPythonPath}` : moduleDir;
  const service = await startUvicornService({
    appDirectory: "apps/worker",
    appImportPath: "test_worker_runtime:app",
    port,
    healthPath: "/health",
    extraEnv: {
      DATA_GENIE_WORKER_DRAIN_SHARED_SECRET: sharedSecret,
      PYTHONPATH: pythonPath,
    },
  });

  return {
    ...service,
    async stop() {
      await service.stop();
      rmSync(moduleDir, { recursive: true, force: true });
    },
  };
}

async function startWorkerRequeueTestService({ port, sharedSecret }) {
  const moduleDir = mkdtempSync(join(tmpdir(), "data-genie-worker-requeue-runtime-"));
  const modulePath = join(moduleDir, "test_worker_requeue_runtime.py");
  writeFileSync(
    modulePath,
    [
      "from datetime import UTC, datetime",
      "from uuid import uuid4",
      "",
      "from app.processor import SyncRunSummary",
      "from app.repository import SyncJobRecord",
      "from app.server import app, get_processor_factory",
      "from tests.in_memory_repository import InMemorySyncRepository",
      "",
      "repository = InMemorySyncRepository(",
      "    jobs=[",
      "        SyncJobRecord(",
      "            id=uuid4(),",
      "            connector_id=uuid4(),",
      "            status='running',",
      "            cursor_token=None,",
      "            stats_json={'claimed_at': datetime(2026, 3, 20, 9, 0, tzinfo=UTC).isoformat()},",
      "            triggered_by_user_id=None,",
      "        )",
      "    ]",
      ")",
      "",
      "class ProcessorStub:",
      "    def __init__(self, repository):",
      "        self.repository = repository",
      "",
      "    def process_next_job(self):",
      "        job = self.repository.claim_next_queued_job()",
      "        if job is None:",
      "            return None",
      "        return SyncRunSummary(",
      "            job_id=str(job.id),",
      "            connector_id=str(job.connector_id),",
      "            connector_type='google_drive',",
      "            status='succeeded',",
      "            document_count=0,",
      "            chunk_count=0,",
      "        )",
      "",
      "processor = ProcessorStub(repository)",
      "app.dependency_overrides[get_processor_factory] = lambda: (lambda: processor)",
      "",
    ].join("\n"),
  );

  const existingPythonPath = process.env.PYTHONPATH;
  const pythonPath = existingPythonPath ? `${moduleDir}:${existingPythonPath}` : moduleDir;
  const service = await startUvicornService({
    appDirectory: "apps/worker",
    appImportPath: "test_worker_requeue_runtime:app",
    port,
    healthPath: "/health",
    extraEnv: {
      DATA_GENIE_WORKER_DRAIN_SHARED_SECRET: sharedSecret,
      PYTHONPATH: pythonPath,
    },
  });

  return {
    ...service,
    async stop() {
      await service.stop();
      rmSync(moduleDir, { recursive: true, force: true });
    },
  };
}

async function startApiDrainTestService({ port, workerBaseUrl, sharedSecret }) {
  const moduleDir = mkdtempSync(join(tmpdir(), "data-genie-api-runtime-"));
  const modulePath = join(moduleDir, "test_api_runtime.py");
  writeFileSync(
    modulePath,
    [
      "from app.main import app",
      "from app.db.session import get_db_session",
      "import app.auth.service as auth_service",
      "import app.connectors.service as connector_service",
      "",
      "class SessionStub:",
      "    def add(self, _value):",
      "        return None",
      "",
      "    def commit(self):",
      "        return None",
      "",
      "class SettingsStub:",
      `    worker_base_url = "${workerBaseUrl}"`,
      `    worker_drain_shared_secret = "${sharedSecret}"`,
      "    worker_request_timeout_seconds = 5.0",
      "",
      "session = SessionStub()",
      "app.dependency_overrides[get_db_session] = lambda: session",
      "auth_service.ensure_actor_persisted = lambda _session, actor: actor",
      "connector_service.ensure_actor_persisted = lambda _session, actor: actor",
      "connector_service.get_settings = lambda: SettingsStub()",
      "",
    ].join("\n"),
  );

  const existingPythonPath = process.env.PYTHONPATH;
  const pythonPath = existingPythonPath ? `${moduleDir}:${existingPythonPath}` : moduleDir;
  const service = await startUvicornService({
    appDirectory: "apps/api",
    appImportPath: "test_api_runtime:app",
    port,
    healthPath: "/api/health",
    extraEnv: {
      PYTHONPATH: pythonPath,
    },
  });

  return {
    ...service,
    async stop() {
      await service.stop();
      rmSync(moduleDir, { recursive: true, force: true });
    },
  };
}

test("runtime server serves health, runtime config, assets, and SPA fallback", async () => {
  const runtime = await startServer({
    apiBaseUrl: "https://api.example.com",
    devUserEmail: "alex@example.com",
    devActorEnabled: true,
  });

  try {
    const healthResponse = await fetch(`${runtime.baseUrl}/health`);
    assert.equal(healthResponse.status, 200);
    assert.deepEqual(await healthResponse.json(), { status: "ok" });

    const runtimeConfigResponse = await fetch(`${runtime.baseUrl}/runtime-config.js`);
    assert.equal(runtimeConfigResponse.status, 200);
    assert.match(
      await runtimeConfigResponse.text(),
      /window\.__DATA_GENIE_RUNTIME_CONFIG__ = \{ apiBaseUrl: "https:\/\/api\.example\.com", devUserEmail: "alex@example\.com", devActorEnabled: true \};/,
    );

    const assetResponse = await fetch(`${runtime.baseUrl}/assets/app.js`);
    assert.equal(assetResponse.status, 200);
    assert.equal(
      assetResponse.headers.get("cache-control"),
      "public, max-age=31536000, immutable",
    );
    assert.match(await assetResponse.text(), /runtime asset/);

    const fallbackResponse = await fetch(`${runtime.baseUrl}/de/chat`);
    assert.equal(fallbackResponse.status, 200);
    assert.equal(fallbackResponse.headers.get("cache-control"), "no-cache");
    assert.match(await fallbackResponse.text(), /runtime shell/);
  } finally {
    await runtime.stop();
  }
});

test(
  "runtime stack smoke covers api, worker, and built web server endpoints together",
  { timeout: 30000 },
  async () => {
    const apiPort = await getFreePort();
    const workerPort = await getFreePort();
    const apiService = await startUvicornService({
      appDirectory: "apps/api",
      appImportPath: "app.main:app",
      port: apiPort,
      healthPath: "/api/health",
    });
    const workerService = await startUvicornService({
      appDirectory: "apps/worker",
      appImportPath: "app.server:app",
      port: workerPort,
      healthPath: "/health",
    });
    const webRuntime = await startServer({ apiBaseUrl: apiService.baseUrl });

    try {
      assert.deepEqual(await waitForJson(`${apiService.baseUrl}/api/health`), { status: "ok" });
      assert.deepEqual(await waitForJson(`${workerService.baseUrl}/health`), { status: "ok" });
      assert.deepEqual(await waitForJson(`${webRuntime.baseUrl}/health`), { status: "ok" });
      const bootstrap = await waitForJson(`${apiService.baseUrl}/api/bootstrap`);
      assert.equal(bootstrap.app_name, "Data Genie API");
      assert.equal(bootstrap.environment, "development");
      assert.equal(bootstrap.auth_mode, "development");
      assert.equal(bootstrap.database_configured, true);
      assert.equal(bootstrap.oidc_ready, false);
      assert.ok(Array.isArray(bootstrap.available_search_languages));
      assert.ok(bootstrap.available_search_languages.includes("en"));
      assert.ok(bootstrap.available_search_languages.includes("de"));
      assert.deepEqual(bootstrap.default_search_languages, ["en", "de"]);

      const runtimeConfigResponse = await fetch(`${webRuntime.baseUrl}/runtime-config.js`);
      assert.equal(runtimeConfigResponse.status, 200);
      assert.match(
        await runtimeConfigResponse.text(),
        new RegExp(
          `window\\.__DATA_GENIE_RUNTIME_CONFIG__ = \\{ apiBaseUrl: "${escapeRegExp(apiService.baseUrl)}", devUserEmail: "", devActorEnabled: false \\};`,
        ),
      );
    } finally {
      await webRuntime.stop();
      await workerService.stop();
      await apiService.stop();
    }
  },
);

test(
  "runtime stack smoke enforces the worker drain shared-secret guard when configured",
  { timeout: 30000 },
  async () => {
    const workerPort = await getFreePort();
    const workerService = await startWorkerTestService({
      port: workerPort,
      sharedSecret: "runtime-worker-secret",
    });

    try {
      const unauthorizedResponse = await fetch(`${workerService.baseUrl}/internal/sync/drain`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ max_runs: 1 }),
      });
      assert.equal(unauthorizedResponse.status, 401);
      assert.deepEqual(await unauthorizedResponse.json(), {
        detail: "Worker drain token is required for this endpoint.",
      });

      const authorizedResponse = await fetch(`${workerService.baseUrl}/internal/sync/drain`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Data-Genie-Worker-Token": "runtime-worker-secret",
        },
        body: JSON.stringify({ max_runs: 1 }),
      });
      assert.equal(authorizedResponse.status, 200);

      const authorizedPayload = await authorizedResponse.json();
      assert.equal(authorizedPayload.processed_runs, 0);
      assert.equal(authorizedPayload.succeeded_runs, 0);
      assert.equal(authorizedPayload.failed_runs, 0);
      assert.equal(authorizedPayload.total_document_count, 0);
      assert.equal(authorizedPayload.total_chunk_count, 0);
      assert.equal(authorizedPayload.idle_polls, 1);
      assert.equal(authorizedPayload.last_job_status, null);
      assert.equal(authorizedPayload.last_job_id, null);
      assert.deepEqual(authorizedPayload.claimed_job_ids, []);
      assert.deepEqual(authorizedPayload.processed_connector_types, []);
      assert.equal(authorizedPayload.claimed_job_count, 0);
      assert.equal(authorizedPayload.max_runs, 1);
      assert.equal(authorizedPayload.max_runs_reached, false);
      assert.equal(typeof authorizedPayload.duration_seconds, "number");
      assert.match(authorizedPayload.started_at, /^\d{4}-\d{2}-\d{2}T/);
      assert.match(authorizedPayload.completed_at, /^\d{4}-\d{2}-\d{2}T/);
    } finally {
      await workerService.stop();
    }
  },
);

test(
  "runtime stack smoke can requeue stale worker jobs through the api-backed drain flow",
  { timeout: 30000 },
  async () => {
    const workerPort = await getFreePort();
    const apiPort = await getFreePort();
    const sharedSecret = "runtime-worker-secret";
    const workerService = await startWorkerRequeueTestService({
      port: workerPort,
      sharedSecret,
    });
    const apiService = await startApiDrainTestService({
      port: apiPort,
      workerBaseUrl: workerService.baseUrl,
      sharedSecret,
    });

    try {
      const response = await fetch(`${apiService.baseUrl}/api/connectors/operations/drain`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Data-Genie-User": "admin@example.com",
          "X-Data-Genie-Name": "Admin Example",
          "X-Data-Genie-Admin": "true",
          "X-Data-Genie-Principals": "admin@example.com,group:platform-admins",
        },
        body: JSON.stringify({ max_runs: 1, requeue_stale_running_jobs: true }),
      });
      assert.equal(response.status, 200);

      const payload = await response.json();
      assert.equal(payload.event_name, "worker.drain.requested");
      assert.equal(payload.metadata_json.requeue_stale_running_jobs, true);
      assert.equal(payload.summary.processed_runs, 1);
      assert.equal(payload.summary.succeeded_runs, 1);
      assert.equal(payload.summary.failed_runs, 0);
      assert.equal(payload.summary.claimed_job_count, 1);
      assert.equal(payload.summary.max_runs_reached, true);
      assert.deepEqual(payload.summary.processed_connector_types, ["google_drive"]);
    } finally {
      await apiService.stop();
      await workerService.stop();
    }
  },
);
