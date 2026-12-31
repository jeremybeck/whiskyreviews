import assert from "node:assert/strict";
import { test } from "node:test";
import { readFile, mkdtemp, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { Pool } from "pg";
import { initialize } from "../src/lib/store.ts";
import { CatalogError, exporterHash, parseBundle, type Bundle, type BundleSource } from "../src/lib/catalog-contract.ts";
import { importCatalog, USER_REFERENCES, assertUserReferenceRegistry, type UserReference } from "../src/lib/catalog-import.ts";
import { importTls, importConnectionOptions } from "../src/lib/catalog-connection.ts";
import { readCatalogStatus, catalogHealthResponse } from "../src/lib/catalog-status.ts";

const fixture: BundleSource = {
  bundleText: await readFile(new URL("./fixtures/catalog-bundle.fixture.json", import.meta.url), "utf8"),
  ontologyText: await readFile(new URL("./fixtures/catalog-ontology.fixture.json", import.meta.url), "utf8"),
};
const fixtureHash = JSON.parse(fixture.bundleText).meta.bundle_hash;
function changed(edit: (bundle: Bundle) => void): BundleSource {
  const bundle = JSON.parse(fixture.bundleText) as Bundle; edit(bundle);
  let source = { bundleText: JSON.stringify(bundle), ontologyText: fixture.ontologyText };
  bundle.meta.bundle_hash = exporterHash(source);
  source = { ...source, bundleText: JSON.stringify(bundle) };
  return source;
}
const code = (expected: string) => (error: unknown) => error instanceof CatalogError && error.code === expected;

test("shared Python exporter hash fixture preserves float/int, exponent, Unicode and large integers", () => {
  assert.equal(parseBundle(fixture).hash, fixtureHash);
  assert.ok(fixture.bundleText.includes('"abv": 0.0'));
  const rounded = { bundleText: JSON.stringify(JSON.parse(fixture.bundleText)), ontologyText: fixture.ontologyText };
  assert.notEqual(exporterHash(rounded), fixtureHash, "ordinary JS number reserialization changes this Python fixture");
});

test("bad hash and unsupported versions fail before any database connection", async () => {
  let connections = 0;
  const pool = { connect() { connections++; throw new Error("must not connect"); } } as unknown as Pool;
  await assert.rejects(() => importCatalog(pool, { ...fixture, bundleText: fixture.bundleText.replace("Synthetic Oak", "Changed Oak") }), code("BUNDLE_HASH_MISMATCH"));
  for (const value of [99, null, "1"]) await assert.rejects(() => importCatalog(pool, changed((b) => { Object.assign(b.meta, { catalog_schema_version: value }); })), code("UNSUPPORTED_CATALOG_VERSION"));
  await assert.rejects(() => importCatalog(pool, changed((b) => { b.meta.ontology_version = "future"; })), code("UNSUPPORTED_ONTOLOGY_VERSION"));
  assert.equal(connections, 0);
});

test("operator refuses effective-host overrides before pg can bypass TLS locality", () => {
  for (const key of ["host", "hostaddr", "port"]) {
    const url = new URL("postgresql://localhost/example");
    url.searchParams.set(key, key === "port" ? "6543" : "remote.example.test");
    assert.throws(() => importConnectionOptions(url.toString()), code("UNSUPPORTED_CONNECTION_PARAMETERS"));
  }
  assert.equal(importConnectionOptions("postgresql://localhost:55439/example").ssl, false);
  assert.deepEqual(importConnectionOptions("postgresql://db.example.test/example").ssl, { rejectUnauthorized: true });
});

test("operator TLS cannot be weakened on a non-local hostname", () => {
  assert.deepEqual(importTls("db.example.test", null), { rejectUnauthorized: true });
  assert.deepEqual(importTls("db.example.test", "require"), { rejectUnauthorized: true });
  assert.throws(() => importTls("db.example.test", "disable"), code("CATALOG_TLS_REQUIRED"));
  assert.throws(() => importTls("db.example.test", "prefer"), code("CATALOG_TLS_REQUIRED"));
  assert.equal(importTls("localhost", null), false);
  assert.deepEqual(importTls("localhost.example.test", null), { rejectUnauthorized: true });
});

let serial = 0;
async function database(run: (pool: Pool, connection: string) => Promise<void>, migrate = true) {
  const admin = new Pool({ connectionString: process.env.TEST_DATABASE_URL });
  const schema = `catalog_test_${process.pid}_${serial++}`;
  await admin.query(`CREATE SCHEMA ${schema}`);
  const url = new URL(process.env.TEST_DATABASE_URL!);
  url.searchParams.set("options", `-c search_path=${schema}`);
  const pool = new Pool({ connectionString: url.toString() });
  try { if (migrate) await initialize(pool, ""); await run(pool, url.toString()); }
  finally { await pool.end(); await admin.query(`DROP SCHEMA ${schema} CASCADE`); await admin.end(); }
}
async function snapshot(pool: Pool) {
  const tables = ["catalog_meta", "catalog_expression", "catalog_alias", "catalog_release", "catalog_review", "catalog_redirect", "catalog_known_id", "allowlist", "app_user", "app_setting"];
  const data = [];
  for (const table of tables) data.push((await pool.query(`SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text), '[]'::jsonb) AS doc FROM ${table} t`)).rows[0].doc);
  return JSON.stringify(data);
}
const real = { skip: !process.env.TEST_DATABASE_URL };

test("real Postgres import, repeat no-op and dry run leave exact expected state", real, async () => database(async (pool) => {
  const empty = await snapshot(pool);
  assert.equal((await importCatalog(pool, fixture, { dryRun: true })).result, "dry_run");
  assert.equal(await snapshot(pool), empty);
  const imported = await importCatalog(pool, fixture);
  assert.equal(imported.result, "imported");
  assert.equal(imported.after.expression, 1); assert.equal(imported.after.review, 1);
  const before = await snapshot(pool);
  assert.equal((await importCatalog(pool, fixture)).result, "unchanged");
  assert.equal(await snapshot(pool), before);
  const row = (await pool.query("SELECT card,profile,review_count FROM catalog_expression")).rows[0];
  assert.equal(row.review_count, 1); assert.equal(row.profile.fingerprints[0].phase_review_count, 1);
  assert.equal((await pool.query("SELECT doc FROM catalog_review")).rows[0].doc.quote_excerpt, "Synthetic smoke quote.");
  assert.equal((await pool.query("SELECT counts FROM catalog_meta")).rows[0].counts.tastings_assigned, 1);
}));

test("count mismatch rolls back replacement, metadata and all permanent history", real, async () => database(async (pool) => {
  await importCatalog(pool, fixture); const before = await snapshot(pool);
  await assert.rejects(() => importCatalog(pool, changed((b) => { b.meta.counts.tastings_assigned++; b.expressions[0].display_name = "Synthetic changed"; })), code("CATALOG_COUNT_MISMATCH"));
  assert.equal(await snapshot(pool), before);
}));

test("known IDs cannot vanish even without any historical redirect; releases protected too", real, async () => database(async (pool) => {
  const withoutRedirect = changed((b) => { b.redirects = []; });
  await importCatalog(pool, withoutRedirect); const before = await snapshot(pool);
  const renamed = changed((b) => {
    b.redirects = []; b.expressions[0].expression_id = "fixture-expression-b";
    b.aliases[0].expression_id = "fixture-expression-b"; b.releases[0].expression_id = "fixture-expression-b";
    b.reviews[0].expression_id = "fixture-expression-b"; b.fingerprints.forEach((p) => { p.expression_id = "fixture-expression-b"; });
  });
  await assert.rejects(() => importCatalog(pool, renamed), code("UNRESOLVED_ID"));
  assert.equal(await snapshot(pool), before);
  const removedRelease = changed((b) => { b.redirects = []; b.releases = []; b.meta.counts.releases = 0; b.reviews[0].release_id = null; });
  await assert.rejects(() => importCatalog(pool, removedRelease), code("UNRESOLVED_ID"));
  assert.equal(await snapshot(pool), before);
}));

test("redirect sources cannot be removed, and loops or dangling targets refuse atomically", real, async () => database(async (pool) => {
  await importCatalog(pool, fixture); const before = await snapshot(pool);
  const cases: [BundleSource, string][] = [
    [changed((b) => { b.redirects = []; }), "REDIRECT_HISTORY_CHANGED"],
    [changed((b) => { b.redirects[0].target_id = "fixture-cycle"; b.redirects.push({ source_id: "fixture-cycle", target_id: "fixture-old-a" }); }), "REDIRECT_LOOP"],
    [changed((b) => { b.redirects[0].target_id = "missing"; }), "UNRESOLVED_ID"],
  ];
  for (const [source, expected] of cases) { await assert.rejects(() => importCatalog(pool, source), code(expected)); assert.equal(await snapshot(pool), before); }
}));

test("exporter-flattened repeated merges retain immutable history and user refs; unrelated retarget rolls back", real, async () => database(async (pool) => {
  await importCatalog(pool, fixture);
  await pool.query("CREATE TABLE merge_favorite (expression_id text)");
  await pool.query("INSERT INTO merge_favorite VALUES ('fixture-old-a'),('fixture-expression-a')");
  const registry: UserReference[] = [...USER_REFERENCES, { table: "merge_favorite", column: "expression_id", kind: "expression" }];
  function merge(id: string, prior: string[]) {
    return changed((b) => {
      b.expressions[0].expression_id = id; b.aliases[0].expression_id = id;
      b.releases[0].expression_id = id; b.reviews[0].expression_id = id;
      b.fingerprints.forEach((p) => { p.expression_id = id; });
      b.ratings.forEach((r) => { r.expression_id = id; });
      b.redirects = ["fixture-old-a", ...prior].map((source_id) => ({ source_id, target_id: id }));
    });
  }
  const second = merge("fixture-expression-b", ["fixture-expression-a"]);
  assert.equal((await importCatalog(pool, second, { userReferences: registry })).result, "imported");
  const history = (await pool.query("SELECT source_id,target_id,first_seen_hash FROM catalog_redirect ORDER BY source_id")).rows;
  assert.equal(history.find((r) => r.source_id === "fixture-old-a").target_id, "fixture-expression-a");
  assert.equal(history.find((r) => r.source_id === "fixture-old-a").first_seen_hash, fixtureHash);
  const before = await snapshot(pool);
  const third = merge("fixture-expression-c", ["fixture-expression-a", "fixture-expression-b"]);
  assert.equal((await importCatalog(pool, third, { dryRun: true, userReferences: registry })).result, "dry_run");
  assert.equal(await snapshot(pool), before);
  assert.equal((await importCatalog(pool, third, { userReferences: registry })).result, "imported");
  assert.equal((await importCatalog(pool, third, { userReferences: registry })).result, "unchanged");
  const after = (await pool.query("SELECT source_id,target_id,first_seen_hash FROM catalog_redirect ORDER BY source_id")).rows;
  for (const row of history) assert.deepEqual(after.find((r) => r.source_id === row.source_id), row);
  assert.equal(after.find((r) => r.source_id === "fixture-expression-b").target_id, "fixture-expression-c");
  assert.deepEqual((await pool.query("SELECT expression_id FROM merge_favorite ORDER BY expression_id")).rows.map((r) => r.expression_id), ["fixture-expression-a", "fixture-old-a"]);
  assert.equal((await pool.query("SELECT first_seen_hash FROM catalog_known_id WHERE id='fixture-expression-a'")).rows[0].first_seen_hash, fixtureHash);
  const stable = await snapshot(pool);
  const unrelated = JSON.parse(third.bundleText) as Bundle;
  unrelated.expressions.push({ ...unrelated.expressions[0], expression_id: "fixture-unrelated" });
  unrelated.fingerprints.push(...unrelated.fingerprints.map((p) => ({ ...p, expression_id: "fixture-unrelated", phase_review_count: 0, concept_counts: [] })));
  unrelated.meta.counts.expressions_exported++;
  unrelated.redirects.find((r) => r.source_id === "fixture-old-a")!.target_id = "fixture-unrelated";
  const bad = { bundleText: JSON.stringify(unrelated), ontologyText: fixture.ontologyText };
  unrelated.meta.bundle_hash = exporterHash(bad); bad.bundleText = JSON.stringify(unrelated);
  await assert.rejects(() => importCatalog(pool, bad, { userReferences: registry }), code("REDIRECT_HISTORY_CHANGED"));
  assert.equal(await snapshot(pool), stable);
  await pool.query("INSERT INTO merge_favorite VALUES ('missing')");
  await assert.rejects(() => importCatalog(pool, third, { userReferences: registry }), code("UNRESOLVED_ID"));
}));

test("user-reference registry detects new migration columns, refuses unresolved rows, never rewrites users", real, async () => database(async (pool) => {
  await importCatalog(pool, fixture);
  await pool.query("CREATE TABLE future_saved (expression_id text, release_id text)");
  await pool.query("INSERT INTO future_saved VALUES ('missing','fixture-release-a')");
  await assert.rejects(() => assertUserReferenceRegistry(pool), code("USER_REFERENCE_REGISTRY_INCOMPLETE"));
  const registry: UserReference[] = [...USER_REFERENCES, { table: "future_saved", column: "expression_id", kind: "expression" }, { table: "future_saved", column: "release_id", kind: "release" }];
  await assert.rejects(() => importCatalog(pool, fixture, { userReferences: registry }), code("UNRESOLVED_ID"));
  await pool.query("UPDATE future_saved SET expression_id = 'fixture-expression-a'");
  await pool.query("UPDATE future_saved SET release_id = 'missing-release'");
  await assert.rejects(() => importCatalog(pool, fixture, { userReferences: registry }), code("UNRESOLVED_ID"));
  assert.equal((await pool.query("SELECT release_id FROM future_saved")).rows[0].release_id, "missing-release");
  await pool.query("UPDATE future_saved SET release_id = 'fixture-release-a'");
  const next = changed((b) => {
    const id = "fixture-expression-b"; b.expressions[0].expression_id = id; b.aliases[0].expression_id = id;
    b.releases[0].expression_id = id; b.reviews[0].expression_id = id; b.fingerprints.forEach((p) => { p.expression_id = id; });
    b.redirects.push({ source_id: "fixture-expression-a", target_id: id });
  });
  await importCatalog(pool, next, { userReferences: registry });
  assert.equal((await pool.query("SELECT expression_id FROM future_saved")).rows[0].expression_id, "fixture-expression-a");
  assert.equal((await pool.query("SELECT first_seen_hash FROM catalog_redirect WHERE source_id='fixture-old-a'")).rows[0].first_seen_hash, fixtureHash);
  assert.equal((await pool.query("SELECT first_seen_hash FROM catalog_known_id WHERE id='fixture-expression-a'")).rows[0].first_seen_hash, fixtureHash);
}));

test("release redirects retain historical release IDs without changing user rows", real, async () => database(async (pool) => {
  await importCatalog(pool, fixture);
  const replacement = changed((b) => {
    b.releases[0].release_id = "fixture-release-b"; b.reviews[0].release_id = "fixture-release-b";
    b.release_redirects.push({ source_id: "fixture-release-a", target_id: "fixture-release-b" });
  });
  await importCatalog(pool, replacement);
  assert.equal((await pool.query("SELECT target_id FROM catalog_redirect WHERE kind='release'")).rows[0].target_id, "fixture-release-b");
  assert.equal((await pool.query("SELECT first_seen_hash FROM catalog_known_id WHERE kind='release' AND id='fixture-release-a'")).rows[0].first_seen_hash, fixtureHash);
}));

test("concurrent imports serialize into one import and one no-op", real, async () => database(async (pool) => {
  const results = await Promise.all([importCatalog(pool, fixture), importCatalog(pool, fixture)]);
  assert.deepEqual(results.map((r) => r.result).sort(), ["imported", "unchanged"]);
  assert.equal((await pool.query("SELECT count(*) FROM catalog_known_id")).rows[0].count, "3");
}));

test("missing migration refuses without creating schema; incompatible loaded version refuses", real, async () => {
  await database(async (pool) => {
    await assert.rejects(() => importCatalog(pool, fixture), code("CATALOG_MIGRATION_REQUIRED"));
    assert.equal((await pool.query("SELECT to_regclass('catalog_meta') AS t")).rows[0].t, null);
  }, false);
  await database(async (pool) => {
    await importCatalog(pool, fixture); await pool.query("UPDATE catalog_meta SET catalog_schema_version=99");
    const before = await snapshot(pool);
    await assert.rejects(() => importCatalog(pool, fixture), code("CATALOG_SCHEMA_MISMATCH"));
    assert.equal(await snapshot(pool), before);
  });
});

test("real PG empty/loaded/mismatched health and exact startup guard; live import needs no restart", real, async () => database(async (pool, connection) => {
  const guard = () => spawnSync(process.execPath, ["scripts/check-catalog.ts"], { env: { ...process.env, DATABASE_URL: connection }, encoding: "utf8" });
  let status = await readCatalogStatus(pool);
  assert.deepEqual(status, { status: "ok", catalog: "not_loaded" });
  assert.equal(catalogHealthResponse(status).status, 200); assert.equal(guard().status, 0);
  await importCatalog(pool, fixture);
  status = await readCatalogStatus(pool);
  assert.equal(status.catalog, "loaded"); assert.equal(catalogHealthResponse(status).status, 200); assert.equal(guard().status, 0);
  assert.equal((await catalogHealthResponse(status).json()).bundle_hash, fixtureHash);
  await pool.query("UPDATE catalog_meta SET catalog_schema_version=99");
  status = await readCatalogStatus(pool);
  assert.equal(status.catalog, "schema_mismatch"); assert.equal(catalogHealthResponse(status).status, 503); assert.equal(guard().status, 1);
}));

test("CLI rollback, no-op and scrubbed failures never print the environment connection or unknown arguments", real, async () => database(async (pool, connection) => {
  const folder = await mkdtemp(join(tmpdir(), "catalog-fixture-"));
  try {
    await writeFile(join(folder, "bundle.json"), fixture.bundleText); await writeFile(join(folder, "ontology.json"), fixture.ontologyText);
    const run = (args: string[], env: Partial<NodeJS.ProcessEnv> = {}) => spawnSync(process.execPath, ["scripts/import-catalog.ts", ...args], { env: { ...process.env, DATABASE_URL: connection, ...env }, encoding: "utf8" });
    const before = await snapshot(pool);
    const dry = run(["--bundle", folder, "--dry-run"]); assert.equal(dry.status, 0); assert.equal(JSON.parse(dry.stdout).result, "dry_run"); assert.equal(await snapshot(pool), before);
    const imported = run(["--bundle", folder]); assert.equal(imported.status, 0);
    assert.equal(JSON.parse(run(["--bundle", folder]).stdout).result, "unchanged");
    const noPython = run(["--bundle", folder], { PATH: "" }); assert.equal(noPython.status, 1); assert.equal(JSON.parse(noPython.stderr).code, "PYTHON3_REQUIRED");
    const canary = "sensitive-fixture-marker";
    const rejected = run(["--connection", canary]); assert.equal(rejected.status, 1);
    const bad = new URL(connection); bad.username = canary;
    const dbFailure = run(["--bundle", folder], { DATABASE_URL: bad.toString() }); assert.equal(dbFailure.status, 1);
    for (const result of [dry, imported, noPython, rejected, dbFailure]) {
      assert.equal((result.stdout + result.stderr).includes(connection), false);
      assert.equal((result.stdout + result.stderr).includes(canary), false);
    }
  } finally { await rm(folder, { recursive: true, force: true }); }
}));
