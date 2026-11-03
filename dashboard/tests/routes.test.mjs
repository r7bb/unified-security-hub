import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createServer } from "node:net";
import { setTimeout as delay } from "node:timers/promises";
import { after, before, test } from "node:test";

// Isolated test credentials, never read from a developer's environment.
const password = "fixture-password";
let server;
let base;

before(async () => {
  const listener = createServer();
  listener.listen(0, "127.0.0.1");
  await once(listener, "listening");
  const port = listener.address().port;
  await new Promise((resolve) => listener.close(resolve));
  base = `http://127.0.0.1:${port}`;
  server = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1", "--port", String(port)], {
    env: { ...process.env, DASHBOARD_PASSWORD: password, SESSION_SECRET: "fixture-session-secret",
      API_KEY: "fixture-api-key", API_BASE_URL: "http://127.0.0.1:1", NEXT_TELEMETRY_DISABLED: "1" },
    stdio: "ignore",
  });
  for (let attempt = 0; attempt < 150; attempt++) {
    if (server.exitCode !== null) throw new Error("Test server exited; run npm run build before npm test.");
    try {
      if ((await fetch(`${base}/healthz`)).ok) return;
    } catch { /* Server is still starting. */ }
    await delay(100);
  }
  throw new Error("Test server did not start.");
});

after(async () => {
  if (server && server.exitCode === null) {
    const exited = once(server, "exit");
    server.kill();
    await exited;
  }
});

async function login(extra = {}, supplied = password) {
  return fetch(`${base}/login/session`, {
    method: "POST", headers: { "content-type": "application/json", origin: base, ...extra },
    body: JSON.stringify({ password: supplied }),
  });
}

async function session() {
  const response = await login({ "x-forwarded-for": "192.0.2.30" });
  assert.equal(response.status, 200);
  return response.headers.get("set-cookie").split(";")[0];
}

test("real sign-in blocks a ninth attempt despite rotating forged forwarding prefixes", async () => {
  for (let i = 0; i < 8; i++) {
    const response = await login({ "x-forwarded-for": `198.51.100.${i}, 192.0.2.40` }, "wrong");
    assert.equal(response.status, 401);
  }
  const response = await login({ "x-forwarded-for": "198.51.100.99, 192.0.2.40" });
  assert.equal(response.status, 429);
});

test("sign-in issues HttpOnly cookies on HTTP and Secure cookies on HTTPS", async () => {
  const http = await login({ "x-forwarded-proto": "http", "x-forwarded-for": "192.0.2.50" });
  assert.equal(http.status, 200);
  assert.match(http.headers.get("set-cookie"), /httponly/i);
  assert.doesNotMatch(http.headers.get("set-cookie"), /;\s*secure/i);
  const https = await login({ origin: base.replace("http:", "https:"), "x-forwarded-proto": "https",
    "x-forwarded-for": "192.0.2.51" });
  assert.equal(https.status, 200);
  assert.match(https.headers.get("set-cookie"), /;\s*secure/i);
});

test("sign-in rejects missing or foreign Origin and non-JSON bodies", async () => {
  assert.equal((await login({ origin: "" })).status, 403);
  assert.equal((await login({ origin: "https://elsewhere.test" })).status, 403);
  assert.equal((await login({ "content-type": "text/plain" })).status, 403);
});

test("BFF rejects unsigned sessions and tampered session cookies", async () => {
  assert.equal((await fetch(`${base}/bff/scans`)).status, 401);
  const cookie = await session();
  assert.equal((await fetch(`${base}/bff/scans`, { headers: { cookie: `${cookie}tampered` } })).status, 401);
});

test("BFF rejects unsafe path segments before attempting the upstream", async () => {
  const cookie = await session();
  for (const path of ["scans/..%2Fdocs", "scans/foo.bar", "%252e%252e/docs"]) {
    const response = await fetch(`${base}/bff/${path}`, { headers: { cookie } });
    assert.equal(response.status, 404, path);
  }
});

test("authenticated BFF POSTs still reject cross-origin or non-JSON requests", async () => {
  const cookie = await session();
  for (const headers of [
    { origin: "https://elsewhere.test", "content-type": "application/json" },
    { "content-type": "application/json" },
    { origin: base, "content-type": "text/plain" },
  ]) {
    const response = await fetch(`${base}/bff/scans`, { method: "POST", headers: { cookie, ...headers }, body: "{}" });
    assert.equal(response.status, 403);
  }
});

test("valid BFF paths return a controlled 502 when the API is unavailable", async () => {
  const cookie = await session();
  const response = await fetch(`${base}/bff/scans`, { headers: { cookie } });
  assert.equal(response.status, 502);
  assert.deepEqual(await response.json(), { message: "The API did not respond." });
});
