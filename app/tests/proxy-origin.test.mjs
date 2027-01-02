import assert from "node:assert/strict";
import { test } from "node:test";
import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import { once } from "node:events";
import { setTimeout as delay } from "node:timers/promises";
import { parse } from "yaml";
import { Pool } from "pg";
import { encode } from "next-auth/jwt";
import { syntheticCatalog } from "./support/catalog-fixture.ts";
import { initialize } from "../src/lib/store.ts";
import { importCatalog } from "../src/lib/catalog-import.ts";

// Build first; use the production package command's bind settings, like Render.
test("production proxy origin: Google initiation and all error redirects", { timeout: 30000, skip: !process.env.TEST_DATABASE_URL }, async (t) => {
  const blueprint = parse(await readFile(new URL("../../render.yaml", import.meta.url), "utf8"));
  const service = blueprint.services.find((s) => s.name === "drammerly");
  const canonical = service.envVars.find((v) => v.key === "AUTH_URL")?.value;
  const admin = new Pool({ connectionString: process.env.TEST_DATABASE_URL });
  const schema = `catalog_proxy_${process.pid}`;
  let schemaCreated = false, fixturePool, child;
  t.after(async () => {
    if (child && child.exitCode === null) { const stopped = once(child, "exit"); child.kill("SIGTERM"); await stopped; }
    await fixturePool?.end();
    if (schemaCreated) await admin.query(`DROP SCHEMA ${schema} CASCADE`);
    await admin.end();
  });
  await admin.query(`CREATE SCHEMA ${schema}`); schemaCreated = true;
  const fixtureUrl = new URL(process.env.TEST_DATABASE_URL);
  fixtureUrl.searchParams.set("options", `-c search_path=${schema}`);
  fixturePool = new Pool({ connectionString: fixtureUrl.toString() });
  await initialize(fixturePool, "");
  const port = 3194;
  const env = { ...process.env, PORT: String(port), AUTH_SECRET: "offline-proxy-fixture-only-123456789123456789",
    AUTH_GOOGLE_ID: "fixture-client", AUTH_GOOGLE_SECRET: "fixture-not-used", AUTH_TRUST_HOST: "true",
    NEXT_TELEMETRY_DISABLED: "1" };
  delete env.AUTH_URL; delete env.NEXTAUTH_URL; delete env.DRAMMERLY_E2E; delete env.DATABASE_URL;
  env.DATABASE_URL = fixtureUrl.toString();
  if (canonical) env.AUTH_URL = canonical;
  const packageJson = JSON.parse(await readFile(new URL("../package.json", import.meta.url), "utf8"));
  const [executable, ...startArgs] = packageJson.scripts.start.split(/\s+/);
  assert.equal(executable, "next");
  child = spawn(process.execPath, ["--import", "./tests/support/fake-discovery.mjs", "./node_modules/next/dist/bin/next", ...startArgs], { env, stdio: ["ignore", "pipe", "pipe"] });
  let logs = "";
  child.stdout.on("data", (s) => { logs += s; }); child.stderr.on("data", (s) => { logs += s; });
  const base = `http://localhost:${port}`;
  let ready = false;
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(base + "/api/health")).status === 200) { ready = true; break; } } catch {}
    if (child.exitCode !== null) throw new Error("Proxy fixture production server exited: " + logs);
    await delay(100);
  }
  assert.ok(ready, "production server ready before deadline");
  assert.deepEqual(await (await fetch(base + "/api/health")).json(), { status: "ok", catalog: "not_loaded" });
  const proxy = { host: "drammerly.onrender.com", "x-forwarded-host": "drammerly.onrender.com", "x-forwarded-proto": "https" };
  const csrf = await fetch(base + "/api/auth/csrf", { headers: proxy });
  const { csrfToken } = await csrf.json();
  const callbackCookie = csrf.headers.getSetCookie().find((c) => c.startsWith("__Secure-authjs.callback-url="));
  assert.ok(callbackCookie, "production callback URL cookie is present");
  const callbackValue = decodeURIComponent(callbackCookie.split(";")[0].slice(callbackCookie.indexOf("=") + 1));
  assert.equal(new URL(callbackValue).origin, "https://drammerly.onrender.com");
  const cookie = csrf.headers.getSetCookie().map((c) => c.split(";")[0]).join("; ");
  const signin = await fetch(base + "/api/auth/signin/google", { method: "POST", redirect: "manual",
    headers: { ...proxy, cookie, "content-type": "application/x-www-form-urlencoded", "X-Auth-Return-Redirect": "1" },
    body: new URLSearchParams({ csrfToken, callbackUrl: "https://external.invalid/" }) });
  const authorization = new URL((await signin.json()).url);
  assert.equal(authorization.origin, "https://accounts.google.com");
  assert.equal(authorization.searchParams.get("redirect_uri"), "https://drammerly.onrender.com/api/auth/callback/google");
  assert.ok(authorization.searchParams.get("state") || authorization.searchParams.get("code_challenge"), "Auth.js retained OAuth protections");
  assert.equal(canonical, "https://drammerly.onrender.com", "Blueprint configures canonical public auth origin");
  const denied = await fetch(base + "/api/auth/signin/google", { method: "POST", headers: proxy, redirect: "manual" });
  assert.equal(new URL(denied.headers.get("location")).origin, canonical, "CSRF refusal also uses the public origin");
  for (const [error, state] of [["AccessDenied", "not-invited"], ["OAuthCallbackError", "cancelled"], ["Configuration", "network-error"]]) {
    const response = await fetch(base + "/auth-error?error=" + error, { headers: proxy, redirect: "manual" });
    assert.equal(response.status, 307);
    assert.equal(response.headers.get("location"), "/sign-in?state=" + state, "error redirects must stay relative to public origin");
  }
  await fixturePool.query("INSERT INTO allowlist(email) VALUES ('invited@example.test')");
  await fixturePool.query("INSERT INTO app_user(google_id,email,display_name,onboarded_at) VALUES ('google-fixture','invited@example.test','Alex',now())");
  const sessionCookie = "__Secure-authjs.session-token";
  const sessionToken = await encode({ secret: env.AUTH_SECRET, salt: sessionCookie, token: { sub:"google-fixture",email:"invited@example.test",name:"Alex" } });
  const member = { ...proxy, cookie: `${sessionCookie}=${sessionToken}` };
  const anonymous = await fetch(base + "/whisky/fixture-expression-a", { headers:proxy,redirect:"manual" });
  assert.equal(anonymous.status,307);assert.equal(anonymous.headers.get("location"),"/sign-in");
  const anonymousTastings=await fetch(base+'/whisky/fixture-expression-a/tastings',{headers:proxy,redirect:'manual'});
  assert.equal(anonymousTastings.status,307);assert.equal(anonymousTastings.headers.get('location'),'/sign-in');
  const notLoadedTastings=await(await fetch(base+'/whisky/fixture-expression-a/tastings',{headers:member})).text();assert.ok(notLoadedTastings.includes('Catalog not loaded yet.'));
  const anonymousGuide=await fetch(base+"/fingerprint-guide",{headers:proxy,redirect:"manual"});
  assert.equal(anonymousGuide.status,307);assert.equal(anonymousGuide.headers.get("location"),"/sign-in");
  const guide=await (await fetch(base+"/fingerprint-guide?from=%2Fwhisky%2Ffixture-expression-a%3Fafter%3Dfixture-review-009%23tastings",{headers:member})).text();
  assert.ok(guide.includes("How to read a fingerprint") && guide.includes("SAMPLE DATA"),"guide is available before catalog import");
  assert.ok(guide.includes('/whisky/fixture-expression-a?after=fixture-review-009#tastings'));
  const unsafeGuide=await (await fetch(base+"/fingerprint-guide?from=https%3A%2F%2Felsewhere.invalid",{headers:member})).text();
  assert.ok(unsafeGuide.includes('href="/" class="action-button guide-done"') || unsafeGuide.includes('class="action-button guide-done" href="/"'));
  const emptyPage = await (await fetch(base+"/whisky/fixture-expression-a",{headers:member})).text();
  assert.ok(emptyPage.includes("Catalog not loaded yet."));
  const source = await syntheticCatalog();
  const imported = await importCatalog(fixturePool, source);
  const loaded = await fetch(base + "/api/health");
  assert.equal(loaded.status, 200); assert.equal((await loaded.json()).bundle_hash, imported.bundle_hash);
  const rendered = await (await fetch(base + "/whisky/fixture-expression-a", {headers:member})).text();
  assert.ok(rendered.includes("Synthetic Oak") && rendered.includes('data-total="12"') && rendered.includes('data-count="8"'));
  assert.equal((rendered.match(/class="tasting-row"/g) ?? []).length,10);
  assert.ok(rendered.includes("More tastings"));
  // W5a real production handler/storage, with synthetic members and no provider calls.
  const tastingPayload={expressionId:'fixture-old-a',releaseId:'fixture-release-a',rating:8.5,ontologyVersion:JSON.parse(source.ontologyText).ontology_version,picks:{nose:['peaty.smoky_burnt.smoke'],palate:[],finish:[]},notes:'',words:{nose:'Synthetic private note',palate:'',finish:''}};
  const writeHeaders={...member,origin:canonical,'content-type':'application/json'};
  const unauth=await fetch(base+'/api/tastings',{method:'POST',headers:{...proxy,origin:canonical,'content-type':'application/json'},body:JSON.stringify(tastingPayload)});assert.equal(unauth.status,401);
  const cross=await fetch(base+'/api/tastings',{method:'POST',headers:{...writeHeaders,origin:'https://external.invalid'},body:JSON.stringify(tastingPayload)});assert.equal(cross.status,403);
  const put=async(headers,payload=tastingPayload)=>await fetch(base+'/api/tastings',{method:'POST',headers,body:JSON.stringify(payload)});
  const saved=await(await put(writeHeaders)).json();assert.equal(saved.ok,true);assert.equal(saved.value.expressionId,'fixture-expression-a');
  const duplicate=await(await put(writeHeaders,{...tastingPayload,rating:9})).json();assert.equal(duplicate.value.id,saved.value.id);assert.equal(duplicate.value.rating,9);
  const getOwn=async(headers)=>{const response=await fetch(base+'/api/tastings?expression=fixture-expression-a',{headers});assert.equal(response.status,200);assert.ok(response.headers.get('cache-control').includes('no-store'));return (await response.json()).value.own;};
  assert.equal((await getOwn(member)).rating,9);
  const ownPage=await(await fetch(base+'/whisky/fixture-expression-a',{headers:member})).text();assert.ok(ownPage.includes('Edit your tasting')&&ownPage.includes('Your tasting')&&ownPage.includes('Synthetic private note'));
  assert.ok(ownPage.includes('4.0')&&ownPage.includes('based on'));
  await fixturePool.query("INSERT INTO allowlist(email) VALUES ('other@example.test')");await fixturePool.query("INSERT INTO app_user(google_id,email,display_name) VALUES('google-other','other@example.test','Morgan')");
  const otherToken=await encode({secret:env.AUTH_SECRET,salt:sessionCookie,token:{sub:'google-other',email:'other@example.test',name:'Morgan'}}),other={...proxy,cookie:`${sessionCookie}=${otherToken}`};
  assert.equal(await getOwn(other),null);
  const forged=await put({...other,origin:canonical,'content-type':'application/json'},{...tastingPayload,member_google_id:'google-fixture'});assert.equal(forged.status,400);
  const remove=async(headers)=>await fetch(base+'/api/tastings',{method:'DELETE',headers:{...headers,origin:canonical,'content-type':'application/json'},body:JSON.stringify({expressionId:'fixture-expression-a'})});
  assert.equal((await remove(other)).status,200);assert.equal((await getOwn(member)).rating,9);
  assert.equal((await remove(member)).status,200);assert.equal(await getOwn(member),null);
  assert.equal((await fixturePool.query('SELECT count(*) FROM tasting_pick')).rows[0].count,'0');
  const more = await (await fetch(base + "/whisky/fixture-expression-a?after=fixture-review-009", {headers:member})).text();
  assert.equal((more.match(/class="tasting-row"/g) ?? []).length,4);
  for(const filter of ['', '?source=reddit']){
    const all=await(await fetch(base+'/whisky/fixture-expression-a/tastings'+filter,{headers:member})).text();
    assert.ok(all.includes('Every glass tells a story.') && all.includes('14 tastings · Reddit archive'));assert.equal((all.match(/class="tasting-row"/g)??[]).length,10);
    const text=all.replace(/<!--.*?-->/g,'');assert.ok(text.includes('80 on 0–100') && text.includes('8 on 0–10')); assert.ok(all.includes('>Friends<'));
  }
  const allMore=await(await fetch(base+'/whisky/fixture-expression-a/tastings?source=reddit&after=fixture-review-009&backAfter=fixture-review-009&from=%2Fsearch%3Fq%3Doak',{headers:member})).text();
  assert.equal((allMore.match(/class="tasting-row"/g)??[]).length,4);assert.ok(allMore.includes('after=fixture-review-009&amp;from=%2Fsearch%3Fq%3Doak#tastings'));
  const oldTastings=await fetch(base+'/whisky/fixture-old-a/tastings?source=reddit&after=fixture-review-009&backAfter=fixture-review-009',{headers:member,redirect:'manual'});
  const oldTastingsBody=await oldTastings.text();assert.ok((oldTastings.headers.get('location')??oldTastingsBody).includes('/whisky/fixture-expression-a/tastings?source=reddit'));
  assert.ok((await(await fetch(base+'/whisky/unknown/tastings',{headers:member})).text()).includes('Whisky not found.'));
  const oldPage = await fetch(base + "/whisky/fixture-old-a", {headers:member,redirect:"manual"});
  const oldBody = await oldPage.text();
  assert.ok(oldPage.headers.get("location") === "/whisky/fixture-expression-a" || oldBody.includes("/whisky/fixture-expression-a"));
  assert.ok((await (await fetch(base + "/whisky/unknown",{headers:member})).text()).includes("Whisky not found."));
  await fixturePool.query("INSERT INTO catalog_redirect VALUES ('expression','fixture-cycle','fixture-old-a','synthetic-history')");
  await fixturePool.query("UPDATE catalog_redirect SET target_id='fixture-cycle' WHERE source_id='fixture-old-a'");
  assert.ok((await (await fetch(base + "/whisky/fixture-old-a",{headers:member})).text()).includes("Couldn’t load this whisky."));
  assert.ok((await(await fetch(base+'/whisky/fixture-old-a/tastings',{headers:member})).text()).includes('Couldn’t load tastings.'));
  await fixturePool.query("UPDATE catalog_expression SET name_key='lagavulin 16'");
  const home = await (await fetch(base+"/",{headers:member})).text();
  assert.ok(home.includes("your kind of whisky?"));
  assert.ok(home.includes('class="catalog-row"') && home.includes('/whisky/fixture-expression-a?from='));
  for(const path of ["/","/search?q=Oak"]){const response=await fetch(base+path,{headers:proxy,redirect:"manual"});assert.equal(response.status,307);assert.equal(response.headers.get("location"),"/sign-in");}
  const search=await (await fetch(base+"/search?q=Synthetic",{headers:member})).text();assert.ok(search.includes('class="catalog-row"') && search.includes("Search results"));
  await fixturePool.query("UPDATE catalog_meta SET catalog_schema_version=99");
  const drifted = await fetch(base + "/api/health");
  assert.equal(drifted.status, 503); assert.equal((await drifted.json()).catalog, "schema_mismatch");
});
