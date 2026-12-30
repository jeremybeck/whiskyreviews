import type { Pool, PoolClient } from "pg";
import { poolRatings, type PooledRating } from "./pooled-rating.ts";
import { readSimilarityIndex } from "./whisky-similarity-reader.ts";
import { similarWhiskies, type Recommendation } from "./whisky-similarity.ts";
import { CATALOG_SCHEMA_VERSION } from "./catalog-version.ts";

export const FAMILIES = ["fruity", "floral", "peaty", "cereal", "woody", "feinty", "spicy", "sulphury"] as const;
export const PHASES = ["nose", "palate", "finish"] as const;
export type Family = typeof FAMILIES[number];
export type Phase = typeof PHASES[number];
export const REVIEW_PAGE_SIZE = 10;
export interface Concept { concept_id: string; label: string; family: string | null; parent_id: string | null; level: string }
export interface ConceptCount { concept_id: string; count: number; direct_count: number }
export interface Fingerprint { phase: Phase; phase_review_count: number; concept_counts: ConceptCount[] }
export interface RatingSummary { scale_min: number; scale_max: number; n: number; mean: number; median: number }
export interface ReviewDoc { review_id: string; reviewer: string | null; permalink: string | null; quote_excerpt: string; picks: Record<Phase, string[]>; rating: { score: number; scale_min: number; scale_max: number } | null }
export interface Evidence { id: string; label: string; level: string; family: Family | null; parent: string | null; count: number; directCount: number }
export interface PhaseData { total: number; families: Record<Family, number>; notes: Evidence[] }
export interface WhiskyData {
  related?: Recommendation[];
  id: string; name: string; facts: string[]; tastingCount: number; phases: Record<Phase, PhaseData>;
  pooledRating: PooledRating | null; ratings: RatingSummary[]; reviews: { doc: ReviewDoc; release: Record<string, unknown> | null }[];
  labels: Record<string, string>; hasMore: boolean; nextCursor: string | null;
}
export type WhiskyResult = { state: "ready"; whisky: WhiskyData; requestedId: string } | { state: "not_loaded" | "not_found" | "error" };
export interface ExpressionRow { expression_id: string; display_name: string; review_count: number; card: { age_status: string; age_years: number | null; attributes?: Record<string, string[]>; producers: { display_name: string; role: string }[] }; profile: { fingerprints: Fingerprint[]; ratings: RatingSummary[] } }

export function projectWhisky(row: ExpressionRow, concepts: Concept[], reviews: WhiskyData["reviews"]): WhiskyData {
  const vocabulary = new Map(concepts.map((c) => [c.concept_id, c]));
  const phases = Object.fromEntries(PHASES.map((phase) => {
    const fp = row.profile.fingerprints.find((p) => p.phase === phase);
    if (!fp) throw new Error("Invalid catalog profile");
    const families = Object.fromEntries(FAMILIES.map((f) => [f, fp.concept_counts.find((c) => c.concept_id === f)?.count ?? 0])) as Record<Family, number>;
    const notes = fp.concept_counts.filter((c) => c.count > 0).map((c) => {
      const term = vocabulary.get(c.concept_id);
      if (!term || (term.family !== null && !FAMILIES.includes(term.family as Family))) throw new Error("Invalid catalog vocabulary");
      return { id: c.concept_id, label: term.label, level: term.level, family: term.family as Family | null, parent: term.parent_id, count: c.count, directCount: c.direct_count };
    }).sort((a, b) => b.count - a.count || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    return [phase, { total: fp.phase_review_count, families, notes }];
  })) as Record<Phase, PhaseData>;
  const facts = Object.entries(row.card.attributes ?? {}).sort(([a], [b]) => a.localeCompare(b)).flatMap(([key, values]) => values.map((value) => `${key.replaceAll("_", " ")}: ${value}`));
  if (row.card.age_status === "stated" && row.card.age_years !== null) facts.unshift(`${row.card.age_years} years`);
  if (row.card.age_status === "nas") facts.unshift("No age statement");
  facts.push(...row.card.producers.map((p) => `${p.display_name} · ${p.role}`));
  return { id: row.expression_id, name: row.display_name, facts, tastingCount: row.review_count, phases,
    pooledRating: poolRatings(row.profile.ratings), ratings: row.profile.ratings, reviews: reviews.slice(0, REVIEW_PAGE_SIZE),
    labels: Object.fromEntries(concepts.map((c) => [c.concept_id, c.label])),
    hasMore: reviews.length > REVIEW_PAGE_SIZE, nextCursor: reviews.length > REVIEW_PAGE_SIZE ? reviews[REVIEW_PAGE_SIZE - 1].doc.review_id : null };
}

// All reads share one snapshot: a concurrent catalog replacement cannot mix generations.
// Five data queries on a cold similarity cache (four warm), independent of review count or redirect-chain length; at most 11 review docs.
export async function readWhisky(pool: Pool, id: string, cursor = ""): Promise<WhiskyResult> {
  if (!id || id.length > 256 || cursor.length > 256) return { state: "not_found" };
  let client: PoolClient | undefined;
  let failed = true;
  try {
    client = await pool.connect();
    await client.query("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY");
    await client.query("SET LOCAL statement_timeout = '2000ms'");
    const meta = (await client.query("SELECT bundle_hash,catalog_schema_version,ontology FROM catalog_meta WHERE singleton=true")).rows[0];
    if (!meta) { await client.query("COMMIT"); failed = false; return { state: "not_loaded" }; }
    if (meta.catalog_schema_version !== CATALOG_SCHEMA_VERSION) throw new Error("Catalog unavailable");
    const resolved = (await client.query(`WITH RECURSIVE chain AS (
      SELECT $1::text AS id, ARRAY[$1::text] AS path, false AS cycle, 0 AS depth
      UNION ALL SELECT r.target_id, c.path || r.target_id, r.target_id = ANY(c.path), c.depth+1
      FROM chain c JOIN catalog_redirect r ON r.kind='expression' AND r.source_id=c.id
      WHERE NOT c.cycle AND c.depth < 64
    ) SELECT id,cycle,depth FROM chain ORDER BY depth DESC LIMIT 1`, [id])).rows[0];
    if (resolved.cycle || resolved.depth === 64) throw new Error("Catalog redirect unavailable");
    const row = (await client.query("SELECT expression_id,display_name,review_count,card,profile FROM catalog_expression WHERE expression_id=$1", [resolved.id])).rows[0] as ExpressionRow | undefined;
    if (!row) { await client.query("COMMIT"); failed = false; return { state: "not_found" }; }
    const reviews = (await client.query(`SELECT r.doc, l.doc AS release FROM catalog_review r
      LEFT JOIN catalog_release l ON l.release_id=r.release_id AND l.expression_id=r.expression_id
      WHERE r.expression_id=$1 AND r.ordering_key > $2 ORDER BY r.ordering_key, r.review_id LIMIT $3`,
    [row.expression_id, cursor, REVIEW_PAGE_SIZE + 1])).rows as WhiskyData["reviews"];
    const whisky = projectWhisky(row, meta.ontology.concepts, reviews);
    const index = await readSimilarityIndex(pool, client, meta.bundle_hash);
    whisky.related = similarWhiskies({...whisky,meta:whisky.facts}, index);
    await client.query("COMMIT"); failed = false;
    return { state: "ready", whisky, requestedId: id };
  } catch { return { state: "error" }; }
  finally { client?.release(failed); } // Destroy on failure, including an aborted/timed-out transaction.
}

export async function expressionByName(pool: Pool, name: string): Promise<string | null> {
  try {
    const key = name.normalize("NFKC").toLowerCase().trim().replace(/\s+/g, " ");
    const result = await pool.query("SELECT expression_id FROM catalog_expression WHERE name_key=$1 ORDER BY expression_id LIMIT 2", [key]);
    return result.rows.length === 1 ? result.rows[0].expression_id : null; // Ambiguous names do not select a bottle.
  } catch { return null; }
}
export function originalPost(value: string | null): string | null {
  try { const u = new URL(value ?? ""); return u.protocol === "https:" && (u.hostname === "reddit.com" || u.hostname.endsWith(".reddit.com")) && !u.username && !u.password ? u.href : null; }
  catch { return null; }
}

export function dominantFamily(data: WhiskyData): Family | null {
  const family=FAMILIES.reduce((a,b) => data.phases.nose.families[b] > data.phases.nose.families[a] ? b : a);
  return data.phases.nose.families[family]>0?family:null;
}
