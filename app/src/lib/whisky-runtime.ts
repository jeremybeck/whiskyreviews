import { Pool } from "pg";
import { readWhisky, expressionByName } from "./whisky-data.ts";
let pool: Pool | undefined;
export function pagePool(): Pool {
  if (!process.env.DATABASE_URL) throw new Error("Catalog unavailable");
  // Scoped to page reads. Existing auth/health pools and the importer are unchanged.
  if (!pool) { pool = new Pool({ connectionString: process.env.DATABASE_URL, max: 3, connectionTimeoutMillis: 1500,
    statement_timeout: 2000, query_timeout: 2500, idle_in_transaction_session_timeout: 5000 });
  pool.on("error", ignoreIdleError); } return pool;
}
function ignoreIdleError() { /* Requests return a fixed, safe error state. */ }
export async function getWhisky(id: string, cursor = "") {
  if (process.env.DRAMMERLY_E2E === "1" && process.env.NODE_ENV !== "production") {
    const { fixtureWhisky } = await import("../../tests/support/fixture-whisky.ts"); return fixtureWhisky(id, cursor);
  }
  try { return await readWhisky(pagePool(), id, cursor); } catch { return { state: "error" } as const; }
}
export async function featuredWhisky(name: string) {
  if (process.env.DRAMMERLY_E2E === "1" && process.env.NODE_ENV !== "production") return null;
  try { return await expressionByName(pagePool(), name); } catch { return null; }
}
