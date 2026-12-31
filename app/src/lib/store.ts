import { Pool, type PoolClient } from "pg";
import { readFile, readdir } from "node:fs/promises";
import { join } from "node:path";

export interface Member { googleId: string; email: string; displayName: string }
export interface AuthStore {
  allowed(email: string): Promise<boolean>;
  saveMember(member: Member): Promise<void>;
  member(googleId: string): Promise<Member | null>;
  updateDisplayName(googleId:string,displayName:string):Promise<boolean>;
}
export async function updateMemberName(client:Pick<PoolClient,'query'>,id:string,name:string):Promise<boolean>{
 return (await client.query('UPDATE app_user SET display_name=$2 WHERE google_id=$1',[id,name])).rowCount===1;
}

export function normalizeEmail(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const email = value.trim().toLowerCase();
  return /^[^\s@,]+@[^\s@,]+\.[^\s@,]+$/.test(email) && email.length <= 254 ? email : null;
}

export function invitedEmails(value: string): string[] {
  return [...new Set(value.split(",").filter((s) => s.trim()).map((s) => {
    const email = normalizeEmail(s);
    if (!email) throw new Error("INVITED_EMAILS contains an invalid address");
    return email;
  }))].sort();
}

export async function initialize(pool: Pool, invitations: string): Promise<void> {
  const client = await pool.connect();
  try {
    await client.query("BEGIN");
    // Serializes first-start migration + seed across instances without a second service.
    await client.query("SELECT pg_advisory_xact_lock(74821361)");
    const migrations = (await readdir(join(process.cwd(), "migrations"))).filter((name) => /^\d{3}_[a-z_]+\.sql$/.test(name)).sort();
    for (const name of migrations) await client.query(await readFile(join(process.cwd(), "migrations", name), "utf8"));
    const seeded = await client.query("SELECT value FROM app_setting WHERE name = 'invite-seed-v1'");
    if (!seeded.rowCount) {
      // An existing seed deliberately ignores later startup env, including typos.
      const emails = invitedEmails(invitations);
      if (emails.length) {
        for (const email of emails) await client.query("INSERT INTO allowlist(email) VALUES ($1) ON CONFLICT DO NOTHING", [email]);
        await client.query("INSERT INTO app_setting(name, value) VALUES ('invite-seed-v1', 'done')");
      }
    }
    await client.query("COMMIT");
  } catch (error) {
    await client.query("ROLLBACK");
    throw error;
  } finally { client.release(); }
}

export class PostgresStore implements AuthStore {
  readonly pool: Pool;
  constructor(pool: Pool) { this.pool = pool; }
  async allowed(email: string): Promise<boolean> {
    return (await this.pool.query("SELECT 1 FROM allowlist WHERE email = $1", [email])).rowCount === 1;
  }
  async saveMember(member: Member): Promise<void> {
    // Preserve an existing display name so a later editable name survives Google sign-in.
    await this.pool.query(`INSERT INTO app_user(google_id, email, display_name) VALUES ($1, $2, $3)
      ON CONFLICT (google_id) DO UPDATE SET email = EXCLUDED.email`,
    [member.googleId, member.email, member.displayName]);
  }
  async member(googleId: string): Promise<Member | null> {
    const result = await this.pool.query("SELECT google_id, email, display_name FROM app_user WHERE google_id = $1", [googleId]);
    const row = result.rows[0];
    return row ? { googleId: row.google_id, email: row.email, displayName: row.display_name } : null;
  }
  async updateDisplayName(googleId:string,displayName:string):Promise<boolean>{
    return updateMemberName(this.pool,googleId,displayName);
  }
}

export function databasePool(): Pool {
  if (!process.env.DATABASE_URL) throw new Error("DATABASE_URL is required");
  const pool = new Pool({ connectionString: process.env.DATABASE_URL, max: 5, connectionTimeoutMillis: 5000 });
  pool.on("error", () => { console.error("Database connection unavailable"); });
  return pool;
}

let ready: Promise<AuthStore> | undefined;
export function getStore(): Promise<AuthStore> {
  if (!ready) ready = (async () => {
    // Fixture storage is available only to local dev tests, never a production build.
    if (process.env.DRAMMERLY_E2E === "1") {
      if (process.env.NODE_ENV === "production") throw new Error("Test fixtures forbidden in production");
      const { fixtureStore } = await import("../../tests/support/fixture-store.ts");
      return fixtureStore;
    }
    const pool = databasePool();
    try { await initialize(pool, process.env.INVITED_EMAILS ?? ""); }
    catch (error) { await pool.end(); throw error; }
    return new PostgresStore(pool);
  })().catch((error) => { ready = undefined; throw error; });
  return ready;
}

export async function changeAllowlist(client: Pick<PoolClient, "query">, action: string, address?: string) {
  if (action === "list") return (await client.query("SELECT email, added_at FROM allowlist ORDER BY email")).rows;
  const email = normalizeEmail(address);
  if (!email || !["add", "remove"].includes(action)) throw new Error("Usage: allowlist add|remove EMAIL, or allowlist list");
  if (action === "add") await client.query("INSERT INTO allowlist(email) VALUES ($1) ON CONFLICT DO NOTHING", [email]);
  else await client.query("DELETE FROM allowlist WHERE email = $1", [email]);
  return [];
}
