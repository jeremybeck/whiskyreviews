import { changeAllowlist, databasePool, initialize } from "../src/lib/store.ts";

const [action, email] = process.argv.slice(2);
let pool: ReturnType<typeof databasePool> | undefined;
try {
  pool = databasePool();
  await initialize(pool, process.env.INVITED_EMAILS ?? "");
  const rows = await changeAllowlist(pool, action, email);
  if (action === "list") for (const row of rows) console.log(`${row.email}\t${new Date(row.added_at).toISOString()}`);
  else console.log("Allowlist updated.");
} catch (error) {
  const known = error instanceof Error && ["DATABASE_URL is required", "INVITED_EMAILS contains an invalid address"].includes(error.message);
  console.error(known ? error.message : "Allowlist command failed. Usage: npm run allowlist -- add|remove EMAIL, or list. Check database configuration.");
  process.exitCode = 1;
}
finally { await pool?.end(); }
