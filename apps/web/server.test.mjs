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

async function startServer({
  apiBaseUrl,
  devUserEmail = "",
  devActorEnabled = false,
}) {
  const workdir = mkdtempSync(join(tmpdir(), "data-genie-web-runtime-"));
  mkdirSync(join(workdir, "dist", "assets"), { recursive: true });
  writeFileSync(
    join(workdir, "dist", "index.html"),
    '<!doctype html><html><body><div id="root">runtime shell</div></body></html>',
  );
  writeFileSync(
    join(workdir, "dist", "assets", "app.js"),
    "console.log('runtime asset');\n",
  );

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

async function startUvicornService({
  appDirectory,
  appImportPath,
  port,
  healthPath,
  extraEnv = {},
}) {
  const child = spawn(
    "uv",
    [
      "run",
      "--directory",
      appDirectory,
      "uvicorn",
      appImportPath,
      "--host",
      "127.0.0.1",
      "--port",
      String(port),
    ],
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
      throw new Error(
        `Failed to start ${appImportPath} on port ${port}.\n${details}`,
        { cause: error },
      );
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

    const runtimeConfigResponse = await fetch(
      `${runtime.baseUrl}/runtime-config.js`,
    );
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

test("web and API start with the original auth configuration and no sync service", async () => {
  const apiPort = await getFreePort();
  const api = await startUvicornService({
    appDirectory: "apps/api",
    appImportPath: "app.main:app",
    port: apiPort,
    healthPath: "/api/health",
    extraEnv: {
      DATA_GENIE_AUTH_MODE: "development",
      DATA_GENIE_DEV_USER_EMAIL: "",
    },
  });
  let web;
  try {
    web = await startServer({ apiBaseUrl: api.baseUrl });
    const bootstrap = await waitForJson(`${api.baseUrl}/api/bootstrap`);
    assert.equal(bootstrap.auth_mode, "development");
    assert.equal((await fetch(`${api.baseUrl}/api/connectors`)).status, 404);
    assert.equal(
      (await fetch(`${api.baseUrl}/api/retrieval/search`)).status,
      404,
    );
    assert.equal((await fetch(`${api.baseUrl}/api/chat/settings`)).status, 401);
    assert.match(
      await (await fetch(`${web.baseUrl}/runtime-config.js`)).text(),
      new RegExp(escapeRegExp(api.baseUrl)),
    );
  } finally {
    if (web) await web.stop();
    await api.stop();
  }
});
