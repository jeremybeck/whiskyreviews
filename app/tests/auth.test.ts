import assert from "node:assert/strict";
import { test } from "node:test";
import { spawnSync } from "node:child_process";
import { Pool } from "pg";
import { Auth } from "@auth/core";
import Google from "@auth/core/providers/google";
import { encode } from "next-auth/jwt";
import { authCallbacks } from "../src/lib/auth-policy.ts";
import { changeAllowlist, getStore, initialize, invitedEmails, normalizeEmail, PostgresStore, type AuthStore, type Member } from "../src/lib/store.ts";

function memoryStore() {
  const permitted = new Set(["invited@example.test"]);
  const members = new Map<string, Member>();
  const store: AuthStore = {
    async allowed(email) { return permitted.has(email); },
    async saveMember(member) { members.set(member.googleId, member); },
    async member(id) { return members.get(id) ?? null; },
    async updateDisplayName(id,displayName) { const old=members.get(id);if(!old)return false;members.set(id,{...old,displayName});return true; },
  };
  return { store, permitted, members };
}
const profile = { sub: "google-123", email: " Invited@Example.test ", email_verified: true, name: "Alex" };
const account = { provider: "google", type: "oidc", providerAccountId: "google-123" };

test("normalize/seed addresses strictly and do not reinterpret malformed lists", () => {
  assert.equal(normalizeEmail(" A@Example.test "), "a@example.test");
  assert.equal(normalizeEmail("x' OR 1=1@example.test"), null);
  assert.equal(normalizeEmail(null), null);
  assert.deepEqual(invitedEmails("B@example.test, a@example.test, B@EXAMPLE.test,"), ["a@example.test", "b@example.test"]);
  assert.throws(() => invitedEmails("invalid"));
});

test("signIn requires Google, verified boolean email and current allowlist; stores display name", async () => {
  const { store, members } = memoryStore(); const cb = authCallbacks(async () => store);
  for (const override of [{ email_verified: false }, { email_verified: "true" }, { email: "outsider@example.test" }, { sub: undefined }]) {
    assert.equal(await cb.signIn!({ account, profile: { ...profile, ...override } } as never), false);
  }
  assert.equal(await cb.signIn!({ account: { ...account, provider: "other" }, profile } as never), false);
  assert.equal(members.size, 0);
  assert.equal(await cb.signIn!({ account, profile } as never), true);
  assert.deepEqual(members.get("google-123"), { googleId: "google-123", email: "invited@example.test", displayName: "Alex" });
});

test("JWT refresh rechecks allowlist and identity every time, ignores client update data", async () => {
  const { store, permitted, members } = memoryStore(); const cb = authCallbacks(async () => store);
  await cb.signIn!({ account, profile } as never);
  const token = { sub: "google-123", email: "invited@example.test", name: "Stale name" };
  const fresh = await cb.jwt!({ token, trigger: "update", session: { email: "outsider@example.test", name: "Forged" } } as never);
  assert.equal(fresh?.name, "Alex");
  permitted.delete("invited@example.test");
  assert.equal(await cb.jwt!({ token } as never), null);
  permitted.add("invited@example.test"); members.delete("google-123");
  assert.equal(await cb.jwt!({ token } as never), null);
  const unavailable = authCallbacks(async () => { throw new Error("fixture DB offline"); });
  await assert.rejects(() => Promise.resolve(unavailable.jwt!({ token } as never)));
});

test("post-login redirects ignore external, protocol-relative, backslash and caller destinations", async () => {
  const cb = authCallbacks(async () => memoryStore().store);
  for (const url of ["https://evil.invalid", "//evil.invalid", "/\\evil.invalid", "/other", "javascript:alert(1)"]) {
    assert.equal(await cb.redirect!({ url, baseUrl: "https://drammerly.example" }), "https://drammerly.example/");
  }
});

test("Auth.js session endpoint clears revoked JWTs; cookies are secure in production configuration", async () => {
  const { store, permitted, members } = memoryStore();
  members.set("google-123", { googleId: "google-123", email: "invited@example.test", displayName: "Alex" });
  const secret = "offline-unit-test-only-not-a-deployed-secret-123456";
  const cookie = "__Secure-authjs.session-token";
  const token = await encode({ secret, salt: cookie, token: { sub: "google-123", email: "invited@example.test" } });
  const config = { secret, basePath: "/api/auth", trustHost: true, useSecureCookies: true, providers: [Google],
    session: { strategy: "jwt" as const }, callbacks: authCallbacks(async () => store) };
  const request = () => new Request("https://drammerly.example/api/auth/session", { headers: { cookie: `${cookie}=${token}` } });
  const active = await Auth(request(), config);
  assert.equal((await active.json()).user.name, "Alex");
  const header = active.headers.get("set-cookie") ?? "";
  assert.match(header, /HttpOnly/i); assert.match(header, /Secure/i); assert.match(header, /SameSite=Lax/i);
  permitted.clear();
  const revoked = await Auth(request(), config);
  assert.equal(await revoked.json(), null);
  assert.match(revoked.headers.get("set-cookie") ?? "", /Max-Age=0/i);
});

test("real Postgres migration, concurrent startup, persistent CLI removal and display name", { skip: !process.env.TEST_DATABASE_URL }, async () => {
  // Only a deliberately injected disposable test DB; never DATABASE_URL.
  const admin = new Pool({ connectionString: process.env.TEST_DATABASE_URL });
  const schema = `drammerly_test_${process.pid}`;
  await admin.query(`CREATE SCHEMA ${schema}`);
  const pool = new Pool({ connectionString: process.env.TEST_DATABASE_URL, options: `-c search_path=${schema}` });
  try {
    await assert.rejects(() => initialize(pool, "invalid initial invitation"), /INVITED_EMAILS contains an invalid address/);
    await Promise.all([initialize(pool, "Invited@Example.test"), initialize(pool, "Invited@Example.test")]);
    await initialize(pool, "invited@example.test");
    const store = new PostgresStore(pool);
    assert.equal(await store.allowed("invited@example.test"), true);
    await store.saveMember({ googleId: "g", email: "invited@example.test", displayName: "Chosen name" });
    assert.equal(await store.updateDisplayName("g","Edited name"),true);
    await store.saveMember({ googleId: "g", email: "invited@example.test", displayName: "Google changed" });
    assert.equal((await store.member("g"))?.displayName, "Edited name");
    await changeAllowlist(pool, "remove", "INVITED@example.test");
    await initialize(pool, "invited@example.test");
    assert.equal(await store.allowed("invited@example.test"), false);
    // Once seeded, ignored startup env must not take existing invitations offline.
    await initialize(pool, "invalid later startup value");
    assert.equal(await store.allowed("invited@example.test"), false);
    await changeAllowlist(pool, "add", "New@Example.test");
    const rows = await changeAllowlist(pool, "list");
    assert.deepEqual(rows.map((r) => r.email), ["new@example.test"]);
    await assert.rejects(() => changeAllowlist(pool, "add", "bad address"));
  } finally { await pool.end(); await admin.query(`DROP SCHEMA ${schema} CASCADE`); await admin.end(); }
});

test("migration failure rolls back and releases the same client", async () => {
  const calls: string[] = [];
  const client = { async query(sql: string) { calls.push(sql); if (sql.startsWith("CREATE TABLE")) throw new Error("fixture failure"); return { rowCount: 0 }; }, release() { calls.push("release"); } };
  await assert.rejects(() => initialize({ connect: async () => client } as unknown as Pool, ""));
  assert.equal(calls[0], "BEGIN");
  assert.equal(calls[1], "SELECT pg_advisory_xact_lock(74821361)");
  assert.deepEqual(calls.slice(-2), ["ROLLBACK", "release"]);
});

test("production cannot activate test store fixture", async () => {
  const previous = { NODE_ENV: process.env.NODE_ENV, DRAMMERLY_E2E: process.env.DRAMMERLY_E2E };
  Object.assign(process.env, { NODE_ENV: "production", DRAMMERLY_E2E: "1" });
  try { await assert.rejects(getStore, /Test fixtures forbidden in production/); }
  finally { for (const [key, value] of Object.entries(previous)) { if (value === undefined) delete process.env[key]; else process.env[key] = value; } }
});

test("operator CLIs report missing database configuration without a stack trace", () => {
  for (const file of ["scripts/migrate.ts", "scripts/allowlist.ts"]) {
    const result = spawnSync(process.execPath, [file, "list"], { env: { ...process.env, DATABASE_URL: "" }, encoding: "utf8" });
    assert.equal(result.status, 1);
    assert.equal(result.stderr.trim(), "DATABASE_URL is required");
  }
});
