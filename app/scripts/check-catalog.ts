import { databasePool } from "../src/lib/store.ts";
import { readCatalogStatus } from "../src/lib/catalog-status.ts";

let pool: ReturnType<typeof databasePool> | undefined;
try {
  pool = databasePool();
  const status = await readCatalogStatus(pool);
  if (status.status !== "ok") { console.error(JSON.stringify(status)); process.exitCode = 1; }
  else console.log(JSON.stringify(status));
} catch { console.error("Catalog startup check failed; check database configuration."); process.exitCode = 1; }
finally { await pool?.end(); }
