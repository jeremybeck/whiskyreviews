import assert from "node:assert/strict";
import { test } from "node:test";
import { Pool } from "pg";
import { initialize } from "../src/lib/store.ts";
import { importCatalog } from "../src/lib/catalog-import.ts";
import { readWhisky, expressionByName, originalPost, REVIEW_PAGE_SIZE, PHASES, FAMILIES, dominantFamily } from "../src/lib/whisky-data.ts";
import { syntheticCatalog } from "./support/catalog-fixture.ts";

import {catalogWhisky} from "./support/fixture-catalog.ts";

test("dominant family needs positive evidence and keeps fixed-order ties",()=>{const data=catalogWhisky(0);for(const phase of PHASES)for(const family of FAMILIES)data.phases[phase].families[family]=0;assert.equal(dominantFamily(data),null);data.phases.nose.families.floral=2;assert.equal(dominantFamily(data),"floral");data.phases.nose.families.fruity=2;assert.equal(dominantFamily(data),"fruity");});

const real={skip:!process.env.TEST_DATABASE_URL};let serial=0;
async function database(run:(pool:Pool)=>Promise<void>,load=true) {
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL});const schema=`page_test_${process.pid}_${serial++}`;
 await admin.query(`CREATE SCHEMA ${schema}`);const url=new URL(process.env.TEST_DATABASE_URL!);url.searchParams.set("options",`-c search_path=${schema}`);
 const pool=new Pool({connectionString:url.toString(),max:3,query_timeout:2500,connectionTimeoutMillis:1500});
 try{await initialize(pool,"");if(load)await importCatalog(pool,await syntheticCatalog());await run(pool);}
 finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
}
test("original source links never permit active content, credentials or unrelated hosts",()=>{
 assert.equal(originalPost("javascript:alert(1)"),null);assert.equal(originalPost("https://evilreddit.com/x"),null);assert.equal(originalPost("https://user:pass@reddit.com/x"),null);
 assert.equal(originalPost("https://www.reddit.com/r/Scotch/comments/synthetic/"),"https://www.reddit.com/r/Scotch/comments/synthetic/");
});
test("real PG page evidence equals stored fingerprints and original rating scales; reviews keyset paginate",real,async()=>database(async(pool)=>{
 const first=await readWhisky(pool,"fixture-expression-a");assert.equal(first.state,"ready");if(first.state!=="ready")return;
 assert.equal(first.whisky.tastingCount,14);assert.equal(first.whisky.reviews.length,REVIEW_PAGE_SIZE);assert.equal(first.whisky.hasMore,true);
 assert.equal(first.whisky.phases.nose.notes.find(r=>r.id==="other.unknown")?.family,null);
 const stored=(await pool.query("SELECT profile FROM catalog_expression")).rows[0].profile;
 for(const phase of PHASES){const fp=stored.fingerprints.find((f:{phase:string})=>f.phase===phase);assert.equal(first.whisky.phases[phase].total,fp.phase_review_count);for(const row of fp.concept_counts)assert.equal(first.whisky.phases[phase].notes.find(n=>n.id===row.concept_id)?.count??0,row.count);}
 assert.deepEqual(first.whisky.ratings,stored.ratings);assert.deepEqual(first.whisky.ratings.map(r=>[r.mean,r.scale_min,r.scale_max,r.n]),[[8,0,10,1],[80,0,100,1]]);
 const next=await readWhisky(pool,"fixture-expression-a",first.whisky.nextCursor!);assert.equal(next.state,"ready");if(next.state!=="ready")return;
 assert.equal(next.whisky.reviews.length,4);assert.equal(next.whisky.hasMore,false);assert.equal(new Set([...first.whisky.reviews,...next.whisky.reviews].map(r=>r.doc.review_id)).size,14);
 assert.equal(first.whisky.reviews[0].release?.batch,"Fixture");assert.equal(first.whisky.reviews[1].release,null);
 assert.equal(await expressionByName(pool,"  SYNTHETIC   OAK  "),"fixture-expression-a");
 assert.equal(await expressionByName(pool,"not a bottle"),null);
}));
test("stored multi-hop redirects resolve; unknown ids, cycles and missing targets fail safely",real,async()=>database(async(pool)=>{
 await pool.query("INSERT INTO catalog_redirect VALUES ('expression','fixture-older','fixture-old-a','synthetic-history')");
 const resolved=await readWhisky(pool,"fixture-older");assert.equal(resolved.state,"ready");if(resolved.state==="ready")assert.equal(resolved.whisky.id,"fixture-expression-a");
 assert.deepEqual(await readWhisky(pool,"unknown"),{state:"not_found"});
 await pool.query("UPDATE catalog_redirect SET target_id='fixture-older' WHERE source_id='fixture-old-a'");assert.deepEqual(await readWhisky(pool,"fixture-older"),{state:"error"});
 await pool.query("UPDATE catalog_redirect SET target_id='missing' WHERE source_id='fixture-old-a'");assert.deepEqual(await readWhisky(pool,"fixture-older"),{state:"not_found"});
}));
test("page empty catalog, schema drift and DB failures expose no connection details",real,async()=>database(async(pool)=>{
 assert.deepEqual(await readWhisky(pool,"fixture-expression-a"),{state:"not_loaded"});
 await importCatalog(pool,await syntheticCatalog(3,false));const early=await readWhisky(pool,"fixture-expression-a");assert.equal(early.state,"ready");if(early.state==="ready"){assert.equal(early.whisky.tastingCount,3);assert.deepEqual(early.whisky.ratings,[]);}
 await pool.query("UPDATE catalog_meta SET catalog_schema_version=99");assert.deepEqual(await readWhisky(pool,"fixture-expression-a"),{state:"error"});
},false));
test("page query timeout is bounded and leaves no reusable aborted transaction",real,async()=>database(async(pool)=>{
 const lock=await pool.connect();await lock.query("BEGIN");await lock.query("LOCK catalog_expression IN ACCESS EXCLUSIVE MODE");
 try{const start=Date.now();assert.deepEqual(await readWhisky(pool,"fixture-expression-a"),{state:"error"});assert.ok(Date.now()-start<3500);}
 finally{await lock.query("ROLLBACK");lock.release();}
 assert.equal((await readWhisky(pool,"fixture-expression-a")).state,"ready");
}));

test("invalid rating aggregate in a stored profile fails in loader",real,async()=>database(async(pool)=>{
 for(const rating of [{scale_min:10,scale_max:0,mean:5,n:1},{scale_min:0,scale_max:100,mean:80,n:0},{scale_min:0,scale_max:100,n:1}]){
  await pool.query("UPDATE catalog_expression SET profile=jsonb_set(profile,'{ratings}',$1::jsonb)",[JSON.stringify([rating])]);
  assert.deepEqual(await readWhisky(pool,'fixture-expression-a'),{state:'error'});
 }
}));
