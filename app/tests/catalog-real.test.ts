import {test} from 'node:test';
import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {Pool} from 'pg';
import {performance} from 'node:perf_hooks';
import {readCatalog} from '../src/lib/catalog-reader.ts';
import {catalogInput} from '../src/lib/catalog-navigation.ts';
import {readWhisky,FAMILIES} from '../src/lib/whisky-data.ts';
// Explicitly opt in only after the operator has imported the local bundle into
// their OWN disposable database using the unchanged CLI. No source text output.
test('local bundle structure: full traversal, opens, redirects and bounded timings',{
 skip:!process.env.TEST_DATABASE_URL || process.env.CATALOG_REAL_STRUCTURE!=='1',timeout:120000,
},async()=>{
 const pool=new Pool({connectionString:process.env.TEST_DATABASE_URL,max:3,statement_timeout:2000,query_timeout:2500,connectionTimeoutMillis:1500});
 try{
  const live=(await pool.query('SELECT expression_id,name_key,review_count FROM catalog_expression')).rows as {expression_id:string;name_key:string;review_count:number}[];
  const meta=(await pool.query('SELECT bundle_hash,counts FROM catalog_meta')).rows[0];assert.equal(live.length,meta.counts.expressions_exported);
  const traversal:Record<string,number>={};
  for(const sort of ['most-tasted','a-z']){
   let after='',pages=0;const seen:string[]=[];
   do{const r=await readCatalog(pool,catalogInput({sort,after}));assert.equal(r.state,'ready');if(r.state!=='ready')throw new Error('Catalog unavailable');assert.ok(r.rows.length<=20);seen.push(...r.rows.map(x=>x.id));after=r.nextCursor??'';pages++;assert.ok(pages<=Math.ceil(live.length/20)+1);}while(after);
   const expected=[...live].sort((a,b)=>(sort==='a-z'?0:b.review_count-a.review_count)||Buffer.compare(Buffer.from(a.name_key),Buffer.from(b.name_key))||Buffer.compare(Buffer.from(a.expression_id),Buffer.from(b.expression_id))).map(x=>x.expression_id);
   assert.deepEqual(seen,expected);assert.equal(new Set(seen).size,live.length);traversal[sort]=pages;
  }
  let opened=0;for(const row of live){const result=await readWhisky(pool,row.expression_id);assert.equal(result.state,'ready','every live id opens');if(result.state==='ready')assert.equal(result.whisky.id,row.expression_id);opened++;}
  const redirects=(await pool.query("SELECT source_id,target_id FROM catalog_redirect WHERE kind='expression'")).rows;
  for(const r of redirects){const result=await readWhisky(pool,r.source_id);assert.equal(result.state,'ready','historical id resolves');if(result.state==='ready')assert.equal(result.whisky.id,r.target_id);}
  const familyMs:number[]=[];const familyPages:Record<string,number>={};
  for(const family of FAMILIES)for(let i=0;i<4;i++){
   const started=performance.now(),r=await readCatalog(pool,catalogInput({family}));familyMs.push(performance.now()-started);assert.equal(r.state,'ready');if(r.state==='ready')familyPages[family]=r.rows.length;
  }
  const searchMs:number[]=[];
  for(const row of live.slice(0,32)){
   const q=row.name_key.split(/\s+/).slice(0,2).join(' ');const started=performance.now(),r=await readCatalog(pool,catalogInput({q},'search'));searchMs.push(performance.now()-started);assert.equal(r.state,'ready');if(r.state==='ready')assert.ok(r.rows.length<=25);
  }
  const stats=(values:number[])=>{const a=[...values].sort((x,y)=>x-y);return {n:a.length,min:a[0],p95:a[Math.ceil(a.length*.95)-1],max:a[a.length-1]};};
  const report={bundleHash:meta.bundle_hash,exportedRows:live.length,allIdsOpened:opened,expressionRedirectsResolved:redirects.length,traversalPages:traversal,familyFirstPageRows:familyPages,familyRequestMs:stats(familyMs),searchRequestMs:stats(searchMs),profileFetchLimitBrowse:20,profileFetchLimitSearch:25,scope:'Own disposable Postgres only; aggregate counts/order/timings; no source review content in report.'};
  if(process.env.CATALOG_REAL_REPORT)await writeFile(process.env.CATALOG_REAL_REPORT,JSON.stringify(report,null,2)+'\n');
  console.log(JSON.stringify(report));assert.ok(report.familyRequestMs.p95<350,'family filter requires Director decision before migration fallback');assert.ok(report.searchRequestMs.p95<2000);
 }finally{await pool.end();}
});
