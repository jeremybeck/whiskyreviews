import type { Pool } from "pg";
import { databasePool } from "./store.ts";
import { CATALOG_SCHEMA_VERSION } from "./catalog-version.ts";

export type CatalogStatus =
  | { status: "ok"; catalog: "not_loaded" }
  | { status: "ok"; catalog: "loaded"; bundle_hash: string; catalog_schema_version: number }
  | { status: "error"; catalog: "schema_mismatch" | "unavailable" | "migration_required" | "invalid_metadata"; expected_schema_version: number };

export async function readCatalogStatus(pool: Pick<Pool, "query">): Promise<CatalogStatus> {
  try {
    const row = (await pool.query("SELECT bundle_hash, catalog_schema_version FROM catalog_meta WHERE singleton = true")).rows[0];
    if (!row) return { status: "ok", catalog: "not_loaded" };
    if (row.catalog_schema_version !== CATALOG_SCHEMA_VERSION) return { status: "error", catalog: "schema_mismatch", expected_schema_version: CATALOG_SCHEMA_VERSION };
    if (!/^[a-f0-9]{64}$/.test(row.bundle_hash)) return { status: "error", catalog: "invalid_metadata", expected_schema_version: CATALOG_SCHEMA_VERSION };
    return { status: "ok", catalog: "loaded", bundle_hash: row.bundle_hash, catalog_schema_version: CATALOG_SCHEMA_VERSION };
  } catch (error) {
    return { status: "error", catalog: (error as { code?: string }).code === "42P01" ? "migration_required" : "unavailable", expected_schema_version: CATALOG_SCHEMA_VERSION };
  }
}

let pool: Pool | undefined;
export async function getCatalogStatus(): Promise<CatalogStatus> {
  if (process.env.DRAMMERLY_E2E === "1" && process.env.NODE_ENV !== "production") return { status: "ok", catalog: "not_loaded" };
  try { pool ??= databasePool(); return await readCatalogStatus(pool); }
  catch { return { status: "error", catalog: "unavailable", expected_schema_version: CATALOG_SCHEMA_VERSION }; }
}

export function catalogHealthResponse(state: CatalogStatus): Response {
  return Response.json(state, { status: state.status === "ok" ? 200 : 503, headers: { "Cache-Control": "no-store" } });
}
