import { databasePool, initialize } from "../src/lib/store.ts";

let pool: ReturnType<typeof databasePool> | undefined;
try {
  pool = databasePool();
  await initialize(pool, process.env.INVITED_EMAILS ?? "");
  console.log("Auth schema ready; invitation seed checked.");
} catch (error) {
  const known = error instanceof Error && ["DATABASE_URL is required", "INVITED_EMAILS contains an invalid address"].includes(error.message);
  console.error(known ? error.message : "Auth database initialization failed; check configuration and connectivity.");
  process.exitCode = 1;
}
finally { await pool?.end(); }
