import { resolve } from "node:path";
import { CatalogError, readBundle } from "../src/lib/catalog-contract.ts";
import { importCatalog } from "../src/lib/catalog-import.ts";
import { importPool } from "../src/lib/catalog-connection.ts";

let pool: ReturnType<typeof importPool> | undefined;
try {
  const args = process.argv.slice(2);
  let path = resolve(process.cwd(), "../data/app_bundle/v1"), dryRun = false;
  for (let i = 0; i < args.length; i++) {
    if (args[i] === "--dry-run" && !dryRun) dryRun = true;
    else if (args[i] === "--bundle" && args[i + 1] && !args[i + 1].startsWith("--")) path = resolve(args[++i]);
    else throw new CatalogError("USAGE_IMPORT_CATALOG");
  }
  const source = await readBundle(path);
  pool = importPool(process.env.DATABASE_URL);
  if (new URL(process.env.DATABASE_URL!).hostname.endsWith(".internal")) console.error("Catalog operator import expects an external endpoint; check the dashboard endpoint choice.");
  const result = await importCatalog(pool, source, { dryRun });
  console.log(JSON.stringify(result));
} catch (error) {
  if (error instanceof CatalogError) {
    const ids = error.ids.filter((id) => /^[\p{L}\p{N}_.:-]{1,200}$/u.test(id));
    console.error(JSON.stringify({ result: "refused", code: error.code, ...(ids.length ? { ids } : {}) }));
  } else console.error(JSON.stringify({ result: "refused", code: "CATALOG_IMPORT_FAILED" }));
  process.exitCode = 1;
} finally { await pool?.end(); }
