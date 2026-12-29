import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { spawnSync } from "node:child_process";

import { CATALOG_SCHEMA_VERSION, BUNDLE_VERSION, ONTOLOGY_VERSION } from "./catalog-version.ts";
export { CATALOG_SCHEMA_VERSION, BUNDLE_VERSION, ONTOLOGY_VERSION };
export type Kind = "expression" | "release";
export type Doc = Record<string, unknown>;
export type Phase = "nose" | "palate" | "finish";
export interface Expression extends Doc { expression_id: string; display_name: string; age_status: string; age_years: number | null; producers: { display_name: string; role: string }[]; aliases: string[] }
export interface Release extends Doc { release_id: string; expression_id: string; batch: string | null; vintage_year: number | null; bottling_year: number | null; abv: number | null }
export interface Rating extends Doc { expression_id: string; scale_min: number; scale_max: number; n: number }
export interface Review extends Doc { review_id: string; expression_id: string; release_id: string | null; picks: Record<Phase, string[]>; rating: Doc | null }
export interface Fingerprint { expression_id: string; phase: Phase; phase_review_count: number; concept_counts: { concept_id: string; count: number; direct_count: number }[] }
export interface Redirect { source_id: string; target_id: string }
export interface Bundle {
  meta: { bundle_hash: string; bundle_version: string; ontology_version: string; catalog_schema_version?: number; counts: Record<string, number> };
  expressions: Expression[]; releases: Release[]; reviews: Review[]; ratings: Rating[]; fingerprints: Fingerprint[];
  aliases: { alias: string; expression_id: string; scope_producer_id?: string | null }[];
  redirects: Redirect[]; release_redirects: Redirect[];
}
export interface Ontology { ontology_version: string; concepts: { concept_id: string; parent_id?: string | null; level?: string }[] }
export interface BundleSource { bundleText: string; ontologyText: string }
export interface ParsedBundle { bundle: Bundle; ontology: Ontology; hash: string }
export class CatalogError extends Error {
  readonly code: string;
  readonly ids: string[];
  constructor(code: string, ids: string[] = []) { super(code); this.code = code; this.ids = ids; }
}

// Same stdlib codec and canonical form as src.catalog.app_bundle.bundle_hash.
// Run only in the operator import CLI/tests, never normal app requests. Parsing
// raw JSON here preserves Python float/int distinctions (0.0 vs 0), exponent
// formatting, arbitrary-size integers and Unicode key order exactly.
const HASH_SCRIPT = `import sys,json,hashlib
source=json.load(sys.stdin)
bundle=json.loads(source['bundleText'])
ontology=json.loads(source['ontologyText'])
meta={k:v for k,v in bundle['meta'].items() if k not in ('generated_at','bundle_hash')}
bundle={**bundle,'meta':meta}
encoded=(json.dumps({'bundle':bundle,'ontology':ontology},ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\\n').encode('utf-8')
print(hashlib.sha256(encoded).hexdigest())
`;

export function exporterHash(source: BundleSource): string {
  const result = spawnSync("python3", ["-c", HASH_SCRIPT], { input: JSON.stringify(source), encoding: "utf8", maxBuffer: 1024 * 1024, timeout: 30000 });
  if (result.error && (result.error as NodeJS.ErrnoException).code === "ENOENT") throw new CatalogError("PYTHON3_REQUIRED");
  if (result.error || result.status !== 0 || !/^[a-f0-9]{64}$/.test(result.stdout.trim())) throw new CatalogError("INVALID_BUNDLE_HASH_INPUT");
  return result.stdout.trim();
}

export async function readBundle(path: string): Promise<BundleSource> {
  try {
    const [bundleText, ontologyText] = await Promise.all([readFile(join(path, "bundle.json"), "utf8"), readFile(join(path, "ontology.json"), "utf8")]);
    return { bundleText, ontologyText };
  } catch { throw new CatalogError("BUNDLE_FILES_UNREADABLE"); }
}

export function parseBundle(source: BundleSource): ParsedBundle {
  const hash = exporterHash(source); // Before any DB connection or mutation.
  let bundle: Bundle, ontology: Ontology;
  try { bundle = JSON.parse(source.bundleText); ontology = JSON.parse(source.ontologyText); }
  catch { throw new CatalogError("INVALID_BUNDLE_JSON"); }
  if (bundle.meta?.bundle_hash !== hash) throw new CatalogError("BUNDLE_HASH_MISMATCH");
  const schemaVersion = bundle.meta.catalog_schema_version === undefined ? 1 : bundle.meta.catalog_schema_version;
  if (bundle.meta.bundle_version !== BUNDLE_VERSION || schemaVersion !== CATALOG_SCHEMA_VERSION) throw new CatalogError("UNSUPPORTED_CATALOG_VERSION");
  if (bundle.meta.ontology_version !== ONTOLOGY_VERSION || ontology.ontology_version !== ONTOLOGY_VERSION) throw new CatalogError("UNSUPPORTED_ONTOLOGY_VERSION");
  const arrays = ["expressions", "aliases", "redirects", "release_redirects", "releases", "fingerprints", "ratings", "reviews"];
  if (arrays.some((key) => !Array.isArray(bundle[key as keyof Bundle])) || !Array.isArray(ontology.concepts)) throw new CatalogError("INVALID_BUNDLE_SHAPE");
  for (const key of ["expressions_exported", "tastings_assigned", "releases", "accepted_ratings"]) {
    if (!Number.isSafeInteger(bundle.meta.counts?.[key]) || bundle.meta.counts[key] < 0) throw new CatalogError("INVALID_BUNDLE_COUNTS");
  }
  return { bundle, ontology, hash };
}

export function uniqueIds<T extends object>(rows: T[], key: keyof T): Set<string> {
  const ids = new Set<string>();
  for (const row of rows) {
    const value = row?.[key];
    if (typeof value !== "string" || !value || ids.has(value)) throw new CatalogError("INVALID_OR_DUPLICATE_ID");
    ids.add(value);
  }
  return ids;
}

export function resolveId(id: string, redirects: Map<string, string>, live: Set<string>): string {
  const seen = new Set<string>();
  while (redirects.has(id)) {
    if (seen.has(id)) throw new CatalogError("REDIRECT_LOOP", [...seen]);
    seen.add(id); id = redirects.get(id)!;
  }
  if (!live.has(id)) throw new CatalogError("UNRESOLVED_ID", [id]);
  return id;
}

export function nameKey(value: string): string { return value.normalize("NFKC").toLowerCase().replace(/\s+/g, " ").trim(); }
