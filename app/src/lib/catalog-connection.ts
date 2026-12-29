import { Pool, type PoolConfig } from "pg";
import { isIP } from "node:net";
import { CatalogError } from "./catalog-contract.ts";

export function importTls(hostname: string, mode: string | null): false | { rejectUnauthorized: true } {
  const host = hostname.toLowerCase().replace(/^\[|\]$/g, "");
  const parts = host.split(":");
  const local = host === "localhost" || (isIP(host) === 4 && Number(host.split(".")[0]) === 127) ||
    (isIP(host) === 6 && parts.at(-1) === "1" && parts.slice(0, -1).every((part) => /^0*$/.test(part)));
  if (!local && mode !== null && !["require", "verify-ca", "verify-full"].includes(mode)) throw new CatalogError("CATALOG_TLS_REQUIRED");
  return local && (mode === null || mode === "disable") ? false : { rejectUnauthorized: true };
}

export function importConnectionOptions(value: string | undefined): PoolConfig {
  if (!value) throw new CatalogError("DATABASE_URL_REQUIRED");
  try {
    const url = new URL(value);
    if (!["postgres:", "postgresql:"].includes(url.protocol) || !url.hostname) throw new CatalogError("INVALID_DATABASE_CONFIGURATION");
    // pg applies these query parameters after the URL authority. Reject them so
    // the hostname used for the TLS decision is also the connection destination.
    if ([...url.searchParams.keys()].some((key) => ["host", "hostaddr", "port"].includes(key.toLowerCase()))) throw new CatalogError("UNSUPPORTED_CONNECTION_PARAMETERS");
    const ssl = importTls(url.hostname, url.searchParams.get("sslmode"));
    // pg's URL SSL parameters otherwise override the explicit verified TLS object.
    if (["sslcert", "sslkey", "sslrootcert"].some((key) => url.searchParams.has(key))) throw new CatalogError("UNSUPPORTED_TLS_PARAMETERS");
    url.searchParams.delete("sslmode"); url.searchParams.delete("ssl");
    return { connectionString: url.toString(), ssl, max: 1, connectionTimeoutMillis: 5000 };
  } catch (error) { throw error instanceof CatalogError ? error : new CatalogError("INVALID_DATABASE_CONFIGURATION"); }
}

export function importPool(value: string | undefined): Pool {
  const pool = new Pool(importConnectionOptions(value));
  pool.on("error", () => { /* Query/connection paths report a scrubbed failure. */ });
  return pool;
}
