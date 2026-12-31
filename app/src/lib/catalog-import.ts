import type { Pool, PoolClient } from "pg";
import { CATALOG_SCHEMA_VERSION, CatalogError, nameKey, parseBundle, resolveId, uniqueIds, type BundleSource, type Kind, type ParsedBundle } from "./catalog-contract.ts";

export interface UserReference { table: string; column: string; kind: Kind }
// Add every future user-table catalog ID column here. Naming convention:
// expression_id/release_id, optionally prefixed (e.g. favorite_expression_id).
export const USER_REFERENCES: readonly UserReference[] = [
  {table:'member_pick',column:'expression_id',kind:'expression'},
  {table:'favorite',column:'expression_id',kind:'expression'},
  {table:'wishlist',column:'expression_id',kind:'expression'},
  {table:'tasting',column:'expression_id',kind:'expression'},
  {table:'tasting',column:'release_id',kind:'release'},
];
const quote = (name: string) => '"' + name.replaceAll('"', '""') + '"';
const phases = new Set(["nose", "palate", "finish"]);
type IdentitySets = Record<Kind, Set<string>>;
type RedirectMaps = Record<Kind, Map<string, string>>;

function validate(data: ParsedBundle): { ids: IdentitySets; redirects: RedirectMaps } {
  const b = data.bundle;
  const ids = { expression: uniqueIds(b.expressions, "expression_id"), release: uniqueIds(b.releases, "release_id") };
  uniqueIds(b.reviews, "review_id");
  const concepts = uniqueIds(data.ontology.concepts, "concept_id");
  const redirects: RedirectMaps = { expression: new Map(), release: new Map() };
  for (const [kind, rows] of [["expression", b.redirects], ["release", b.release_redirects]] as const) {
    for (const row of rows) {
      if (!row || typeof row.source_id !== "string" || !row.source_id || typeof row.target_id !== "string" || !row.target_id || redirects[kind].has(row.source_id) || ids[kind].has(row.source_id)) throw new CatalogError("INVALID_REDIRECT");
      redirects[kind].set(row.source_id, row.target_id);
    }
    for (const source of redirects[kind].keys()) resolveId(source, redirects[kind], ids[kind]);
  }
  for (const expression of b.expressions) {
    if (typeof expression.display_name !== "string" || !expression.display_name.trim() || !Array.isArray(expression.aliases) || !Array.isArray(expression.producers) || !["stated", "nas", "unknown"].includes(expression.age_status)) throw new CatalogError("INVALID_EXPRESSION");
    if (expression.producers.some((p) => typeof p?.display_name !== "string" || typeof p.role !== "string")) throw new CatalogError("INVALID_EXPRESSION");
  }
  const releases = new Map(b.releases.map((r) => [r.release_id, r]));
  for (const release of b.releases) if (!ids.expression.has(release.expression_id)) throw new CatalogError("INVALID_RELEASE_PARENT", [release.release_id]);
  const reviewsByExpression = new Map<string, number>();
  for (const review of b.reviews) {
    if (!ids.expression.has(review.expression_id) || (review.release_id !== null && releases.get(review.release_id)?.expression_id !== review.expression_id)) throw new CatalogError("INVALID_REVIEW_PARENT", [review.review_id]);
    reviewsByExpression.set(review.expression_id, (reviewsByExpression.get(review.expression_id) ?? 0) + 1);
    for (const phase of phases) {
      const picks = review.picks?.[phase as "nose" | "palate" | "finish"];
      if (!Array.isArray(picks) || picks.some((id) => !concepts.has(id))) throw new CatalogError("UNKNOWN_REVIEW_CONCEPT", [review.review_id]);
    }
  }
  const seenPhases = new Set<string>();
  for (const fp of b.fingerprints) {
    const key = JSON.stringify([fp.expression_id, fp.phase]);
    if (!ids.expression.has(fp.expression_id) || !phases.has(fp.phase) || seenPhases.has(key) || !Number.isSafeInteger(fp.phase_review_count) || fp.phase_review_count < 0 || fp.phase_review_count > (reviewsByExpression.get(fp.expression_id) ?? 0) || !Array.isArray(fp.concept_counts)) throw new CatalogError("INVALID_FINGERPRINT");
    seenPhases.add(key);
    const seenConcepts = new Set<string>();
    for (const row of fp.concept_counts) {
      if (!concepts.has(row.concept_id) || seenConcepts.has(row.concept_id) || !Number.isSafeInteger(row.count) || row.count < 0 || row.count > fp.phase_review_count || !Number.isSafeInteger(row.direct_count) || row.direct_count < 0 || row.direct_count > row.count) throw new CatalogError("INVALID_CONCEPT_COUNT");
      seenConcepts.add(row.concept_id);
    }
  }
  if (seenPhases.size !== ids.expression.size * phases.size) throw new CatalogError("MISSING_FINGERPRINT_PHASE");
  for (const alias of b.aliases) if (typeof alias.alias !== "string" || !ids.expression.has(alias.expression_id)) throw new CatalogError("INVALID_ALIAS");
  const ratingScales = new Set<string>();
  for (const rating of b.ratings) {
    const key = JSON.stringify([rating.expression_id, rating.scale_min, rating.scale_max]);
    if (!ids.expression.has(rating.expression_id) || !Number.isFinite(rating.scale_min) || !Number.isFinite(rating.scale_max) || rating.scale_min >= rating.scale_max || !Number.isSafeInteger(rating.n) || rating.n < 1 || ratingScales.has(key)) throw new CatalogError("INVALID_RATING_SCALE");
    ratingScales.add(key);
  }
  return { ids, redirects };
}

export async function assertUserReferenceRegistry(client: Pick<PoolClient, "query">, registry: readonly UserReference[] = USER_REFERENCES): Promise<void> {
  const result = await client.query(`SELECT table_name, column_name FROM information_schema.columns
    WHERE table_schema = current_schema() AND table_name NOT IN
    ('catalog_meta','catalog_expression','catalog_alias','catalog_redirect','catalog_known_id','catalog_release','catalog_review')`);
  const columns = new Set(result.rows.map((r) => `${r.table_name}.${r.column_name}`));
  for (const row of result.rows) {
    const kind = /(?:^|_)expression_id$/.test(row.column_name) ? "expression" : /(?:^|_)release_id$/.test(row.column_name) ? "release" : null;
    if (kind && !registry.some((r) => r.table === row.table_name && r.column === row.column_name && r.kind === kind)) throw new CatalogError("USER_REFERENCE_REGISTRY_INCOMPLETE");
  }
  if (registry.some((r) => !columns.has(`${r.table}.${r.column}`))) throw new CatalogError("USER_REFERENCE_REGISTRY_STALE");
}

export interface ImportResult { result: "imported" | "dry_run" | "unchanged"; bundle_hash: string; bundle_version: string; before: Record<string, number>; after: Record<string, number> }
async function counts(client: PoolClient): Promise<Record<string, number>> {
  const result: Record<string, number> = {};
  for (const table of ["expression", "alias", "release", "review", "redirect", "known_id"]) result[table] = Number((await client.query(`SELECT count(*) FROM catalog_${table}`)).rows[0].count);
  return result;
}

function verifyCounts(actual: Record<string, number>, data: ParsedBundle): void {
  const b = data.bundle, expected = b.meta.counts;
  if (actual.expression !== expected.expressions_exported || actual.release !== expected.releases || actual.review !== expected.tastings_assigned || actual.alias !== b.aliases.length || expected.accepted_ratings !== b.reviews.filter((r) => r.rating !== null).length || expected.accepted_ratings !== b.ratings.reduce((n, r) => n + r.n, 0)) throw new CatalogError("CATALOG_COUNT_MISMATCH");
}

async function insertRows(client: PoolClient, sql: string, rows: unknown[][], suffix = ""): Promise<void> {
  // Bounded parameter batches; never interpolate source text or IDs into SQL.
  for (let offset = 0; offset < rows.length; offset += 200) {
    const batch = rows.slice(offset, offset + 200), values: unknown[] = [];
    const groups = batch.map((row) => "(" + row.map((value) => { values.push(value); return "$" + values.length; }).join(",") + ")");
    await client.query(sql + groups.join(",") + suffix, values);
  }
}

export async function importCatalog(pool: Pool, source: BundleSource, options: { dryRun?: boolean; userReferences?: readonly UserReference[] } = {}): Promise<ImportResult> {
  const data = parseBundle(source), { ids, redirects } = validate(data), b = data.bundle;
  let client: PoolClient | undefined;
  try {
    client = await pool.connect();
    await client.query("BEGIN");
    await client.query("SELECT pg_advisory_xact_lock(74821362)");
    if (!(await client.query("SELECT to_regclass('catalog_meta') AS name")).rows[0].name) throw new CatalogError("CATALOG_MIGRATION_REQUIRED");
    const old = (await client.query("SELECT * FROM catalog_meta WHERE singleton = true")).rows[0];
    if (old && old.catalog_schema_version !== CATALOG_SCHEMA_VERSION) throw new CatalogError("CATALOG_SCHEMA_MISMATCH");
    for (const row of (await client.query("SELECT kind, source_id, target_id FROM catalog_redirect ORDER BY kind, source_id")).rows) {
      const graph = redirects[row.kind as Kind], targets = ids[row.kind as Kind];
      // The exporter flattens chains on each export. Preserve the stored edge,
      // while requiring its incoming representation to retain the same meaning.
      if (!graph.has(row.source_id) || resolveId(row.source_id, graph, targets) !== resolveId(row.target_id, graph, targets)) throw new CatalogError("REDIRECT_HISTORY_CHANGED", [row.source_id]);
    }
    for (const row of (await client.query("SELECT kind, id FROM catalog_known_id ORDER BY kind, id")).rows) resolveId(row.id, redirects[row.kind as Kind], ids[row.kind as Kind]);
    const registry = options.userReferences ?? USER_REFERENCES;
    await assertUserReferenceRegistry(client, registry);
    for (const ref of registry) {
      for (const row of (await client.query(`SELECT DISTINCT ${quote(ref.column)} AS id FROM ${quote(ref.table)} WHERE ${quote(ref.column)} IS NOT NULL`)).rows) resolveId(row.id, redirects[ref.kind], ids[ref.kind]);
    }
    const before = await counts(client);
    if (old?.bundle_hash === data.hash) {
      verifyCounts(before, data);
      await client.query("ROLLBACK");
      return { result: "unchanged", bundle_hash: data.hash, bundle_version: b.meta.bundle_version, before, after: before };
    }
    await client.query("DELETE FROM catalog_review; DELETE FROM catalog_alias; DELETE FROM catalog_release; DELETE FROM catalog_expression");
    await insertRows(client, "INSERT INTO catalog_expression(expression_id,display_name,name_key,age_status,age_years,producer_summary,aliases,card,profile,review_count) VALUES ", b.expressions.map((e) => [e.expression_id, e.display_name, nameKey(e.display_name), e.age_status, e.age_years, e.producers.map((p) => `${p.display_name} (${p.role})`).sort().join("; "), JSON.stringify(e.aliases), JSON.stringify(e), JSON.stringify({ fingerprints: b.fingerprints.filter((p) => p.expression_id === e.expression_id), ratings: b.ratings.filter((r) => r.expression_id === e.expression_id) }), b.reviews.filter((r) => r.expression_id === e.expression_id).length]));
    await insertRows(client, "INSERT INTO catalog_alias(ordinal,alias_key,expression_id,alias,scope_producer_id) VALUES ", b.aliases.map((a, i) => [i, nameKey(a.alias), a.expression_id, a.alias, a.scope_producer_id ?? null]));
    await insertRows(client, "INSERT INTO catalog_release(release_id,expression_id,batch,vintage_year,bottling_year,abv,doc) VALUES ", b.releases.map((r) => [r.release_id, r.expression_id, r.batch, r.vintage_year, r.bottling_year, r.abv, JSON.stringify(r)]));
    await insertRows(client, "INSERT INTO catalog_review(review_id,expression_id,release_id,ordering_key,doc) VALUES ", b.reviews.map((r) => [r.review_id, r.expression_id, r.release_id, r.review_id, JSON.stringify(r)]));
    const redirectRows: unknown[][] = [], knownRows: unknown[][] = [];
    for (const kind of ["expression", "release"] as const) {
      for (const [from, target] of redirects[kind]) redirectRows.push([kind, from, target, data.hash]);
      for (const id of new Set([...ids[kind], ...redirects[kind].keys()])) knownRows.push([kind, id, data.hash]);
    }
    await insertRows(client, "INSERT INTO catalog_redirect(kind,source_id,target_id,first_seen_hash) VALUES ", redirectRows, " ON CONFLICT DO NOTHING");
    await insertRows(client, "INSERT INTO catalog_known_id(kind,id,first_seen_hash) VALUES ", knownRows, " ON CONFLICT DO NOTHING");
    await client.query(`INSERT INTO catalog_meta(singleton,bundle_hash,bundle_version,catalog_schema_version,ontology_version,counts,ontology)
      VALUES (true,$1,$2,$3,$4,$5,$6) ON CONFLICT (singleton) DO UPDATE SET
      bundle_hash=EXCLUDED.bundle_hash,bundle_version=EXCLUDED.bundle_version,catalog_schema_version=EXCLUDED.catalog_schema_version,
      ontology_version=EXCLUDED.ontology_version,counts=EXCLUDED.counts,ontology=EXCLUDED.ontology,imported_at=now()`,
    [data.hash, b.meta.bundle_version, CATALOG_SCHEMA_VERSION, b.meta.ontology_version, JSON.stringify(b.meta.counts), JSON.stringify(data.ontology)]);
    const after = await counts(client);
    verifyCounts(after, data);
    await client.query(options.dryRun ? "ROLLBACK" : "COMMIT");
    return { result: options.dryRun ? "dry_run" : "imported", bundle_hash: data.hash, bundle_version: b.meta.bundle_version, before, after };
  } catch (error) {
    if (client) { try { await client.query("ROLLBACK"); } catch {} }
    throw error instanceof CatalogError ? error : new CatalogError("CATALOG_DATABASE_ERROR");
  } finally { client?.release(); }
}
