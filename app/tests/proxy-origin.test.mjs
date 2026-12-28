import assert from "node:assert/strict";
import { test } from "node:test";
import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import { once } from "node:events";
import { setTimeout as delay } from "node:timers/promises";
import { parse } from "yaml";
import { Pool } from "pg";
import { initialize } from "../src/lib/store.ts";
import { importCatalog } from "../src/lib/catalog-import.ts";

// Build first; use the production package command's bind settings, like Render.
test("production proxy origin: Google initiation and all error redirects", { timeout: 30000, skip: !process.env.TEST_DATABASE_URL }, async (t) => {
  const blueprint = parse(await readFile(new URL("../../render.yaml", import.meta.url), "utf8"));
  const service = blueprint.services.find((s) => s.name === "drammerly");
  const canonical = service.envVars.find((v) => v.key === "AUTH_URL")?.value;
  const admin = new Pool({ connectionString: process.env.TEST_DATABASE_URL });
  const schema = `catalog_proxy_${process.pid}`;
  let schemaCreated = false, fixturePool, child;
  t.after(async () => {
    if (child && child.exitCode === null) { const stopped = once(child, "exit"); child.kill("SIGTERM"); await stopped; }
    await fixturePool?.end();
    if (schemaCreated) await admin.query(`DROP SCHEMA ${schema} CASCADE`);
    await admin.end();
  });
  await admin.query(`CREATE SCHEMA ${schema}`); schemaCreated = true;
  const fixtureUrl = new URL(process.env.TEST_DATABASE_URL);
  fixtureUrl.searchParams.set("options", `-c search_path=${schema}`);
  fixturePool = new Pool({ connectionString: fixtureUrl.toString() });
  await initialize(fixturePool, "");
  const port = 3194;
  const env = { ...process.env, PORT: String(port), AUTH_SECRET: "offline-proxy-fixture-only-123456789123456789",
    AUTH_GOOGLE_ID: "fixture-client", AUTH_GOOGLE_SECRET: "fixture-not-used", AUTH_TRUST_HOST: "true",
    NEXT_TELEMETRY_DISABLED: "1" };
  delete env.AUTH_URL; delete env.NEXTAUTH_URL; delete env.DRAMMERLY_E2E; delete env.DATABASE_URL;
  env.DATABASE_URL = fixtureUrl.toString();
  if (canonical) env.AUTH_URL = canonical;
  const packageJson = JSON.parse(await readFile(new URL("../package.json", import.meta.url), "utf8"));
  const [executable, ...startArgs] = packageJson.scripts.start.split(/\s+/);
  assert.equal(executable, "next");
  child = spawn(process.execPath, ["--import", "./tests/support/fake-discovery.mjs", "./node_modules/next/dist/bin/next", ...startArgs], { env, stdio: ["ignore", "pipe", "pipe"] });
  let logs = "";
  child.stdout.on("data", (s) => { logs += s; }); child.stderr.on("data", (s) => { logs += s; });
  const base = `http://localhost:${port}`;
  let ready = false;
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(base + "/api/health")).status === 200) { ready = true; break; } } catch {}
    if (child.exitCode !== null) throw new Error("Proxy fixture production server exited: " + logs);
    await delay(100);
  }
  assert.ok(ready, "production server ready before deadline");
  assert.deepEqual(await (await fetch(base + "/api/health")).json(), { status: "ok", catalog: "not_loaded" });
  const proxy = { host: "drammerly.onrender.com", "x-forwarded-host": "drammerly.onrender.com", "x-forwarded-proto": "https" };
  const csrf = await fetch(base + "/api/auth/csrf", { headers: proxy });
  const { csrfToken } = await csrf.json();
  const callbackCookie = csrf.headers.getSetCookie().find((c) => c.startsWith("__Secure-authjs.callback-url="));
  assert.ok(callbackCookie, "production callback URL cookie is present");
  const callbackValue = decodeURIComponent(callbackCookie.split(";")[0].slice(callbackCookie.indexOf("=") + 1));
  assert.equal(new URL(callbackValue).origin, "https://drammerly.onrender.com");
  const cookie = csrf.headers.getSetCookie().map((c) => c.split(";")[0]).join("; ");
  const signin = await fetch(base + "/api/auth/signin/google", { method: "POST", redirect: "manual",
    headers: { ...proxy, cookie, "content-type": "application/x-www-form-urlencoded", "X-Auth-Return-Redirect": "1" },
    body: new URLSearchParams({ csrfToken, callbackUrl: "https://external.invalid/" }) });
  const authorization = new URL((await signin.json()).url);
  assert.equal(authorization.origin, "https://accounts.google.com");
  assert.equal(authorization.searchParams.get("redirect_uri"), "https://drammerly.onrender.com/api/auth/callback/google");
  assert.ok(authorization.searchParams.get("state") || authorization.searchParams.get("code_challenge"), "Auth.js retained OAuth protections");
  assert.equal(canonical, "https://drammerly.onrender.com", "Blueprint configures canonical public auth origin");
  const denied = await fetch(base + "/api/auth/signin/google", { method: "POST", headers: proxy, redirect: "manual" });
  assert.equal(new URL(denied.headers.get("location")).origin, canonical, "CSRF refusal also uses the public origin");
  for (const [error, state] of [["AccessDenied", "not-invited"], ["OAuthCallbackError", "cancelled"], ["Configuration", "network-error"]]) {
    const response = await fetch(base + "/auth-error?error=" + error, { headers: proxy, redirect: "manual" });
    assert.equal(response.status, 307);
    assert.equal(response.headers.get("location"), "/sign-in?state=" + state, "error redirects must stay relative to public origin");
  }
  const source = {
    bundleText: await readFile(new URL("./fixtures/catalog-bundle.fixture.json", import.meta.url), "utf8"),
    ontologyText: await readFile(new URL("./fixtures/catalog-ontology.fixture.json", import.meta.url), "utf8"),
  };
  const imported = await importCatalog(fixturePool, source);
  const loaded = await fetch(base + "/api/health");
  assert.equal(loaded.status, 200); assert.equal((await loaded.json()).bundle_hash, imported.bundle_hash);
  await fixturePool.query("UPDATE catalog_meta SET catalog_schema_version=99");
  const drifted = await fetch(base + "/api/health");
  assert.equal(drifted.status, 503); assert.equal((await drifted.json()).catalog, "schema_mismatch");
});
