import { createReadStream, existsSync, readFileSync } from "node:fs";
import { extname, join, resolve } from "node:path";
import http from "node:http";

const host = process.env.HOST ?? "0.0.0.0";
const port = Number(process.env.PORT ?? 8080);
const distDir = resolve(process.cwd(), "dist");
const indexHtmlPath = join(distDir, "index.html");

const contentTypes = {
  ".css": "text/css; charset=utf-8",
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
};

const indexHtml = readFileSync(indexHtmlPath);

const server = http.createServer((request, response) => {
  const requestUrl = new URL(request.url ?? "/", `http://${request.headers.host ?? "localhost"}`);
  if (requestUrl.pathname === "/health") {
    response.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
    response.end(JSON.stringify({ status: "ok" }));
    return;
  }
  if (requestUrl.pathname === "/runtime-config.js") {
    const apiBaseUrl = JSON.stringify(process.env.VITE_API_BASE_URL ?? "http://localhost:8000");
    const devUserEmail = JSON.stringify(process.env.DATA_GENIE_DEV_USER_EMAIL ?? "");
    const devActorEnabled = JSON.stringify(process.env.DATA_GENIE_ENABLE_DEV_ACTOR === "true");
    response.writeHead(200, { "Content-Type": "text/javascript; charset=utf-8" });
    response.end(
      `window.__DATA_GENIE_RUNTIME_CONFIG__ = { apiBaseUrl: ${apiBaseUrl}, devUserEmail: ${devUserEmail}, devActorEnabled: ${devActorEnabled} };\n`,
    );
    return;
  }

  const relativePath = requestUrl.pathname === "/" ? "/index.html" : requestUrl.pathname;
  const filePath = join(distDir, relativePath);
  if (existsSync(filePath) && !relativePath.endsWith("/")) {
    response.writeHead(200, {
      "Content-Type": contentTypes[extname(filePath)] ?? "application/octet-stream",
      "Cache-Control": filePath.endsWith(".html") ? "no-cache" : "public, max-age=31536000, immutable",
    });
    createReadStream(filePath).pipe(response);
    return;
  }

  response.writeHead(200, {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-cache",
  });
  response.end(indexHtml);
});

server.listen(port, host, () => {
  console.log(`Data Genie web listening on http://${host}:${port}`);
});
