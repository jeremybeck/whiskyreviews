import assert from 'node:assert/strict';
import {test} from 'node:test';
import {renderToStaticMarkup} from 'react-dom/server';
import {createElement} from 'react';
import type {Pool,PoolClient} from 'pg';
import {PHASES,FAMILIES,type PhaseData,type Family} from '../src/lib/whisky-data.ts';
import {buildSimilarityIndex,similarWhiskies,smoothedRates,resolveSimilarityId,type SimilarityBottle} from '../src/lib/whisky-similarity.ts';
import {createSimilarityCache} from '../src/lib/whisky-similarity-reader.ts';
import {SimilarWhiskies} from '../src/components/similar-whiskies.tsx';
function bottle(id:string,n=20,peat=.8,fruit=.2):SimilarityBottle {
 const phase=():PhaseData=>({total:n,notes:[],families:Object.fromEntries(FAMILIES.map(f=>[f,Math.round(n*(f==='peaty'?peat:f==='fruity'?fruit:0))])) as Record<Family,number>});
 return {id,name:id,meta:[],tastingCount:n,phases:{nose:phase(),palate:phase(),finish:phase()}};
}
test('deterministic 24-axis scoring, self exclusion, top-five bound, explicit name and id ties',()=>{
 const source=bottle('source'),rows=[source,...['f','e','d','c','b','a'].map(id=>bottle(id))];
 rows[1].name='same';rows[2].name='same';
 const forward=similarWhiskies(source,buildSimilarityIndex(rows));
 assert.deepEqual(forward,similarWhiskies(source,buildSimilarityIndex([...rows].reverse())));
 assert.equal(forward.length,5);assert.ok(forward.every(x=>x.id!=='source' && x.similarity===1));
 assert.deepEqual(forward.map(x=>x.id),['a','b','c','d','e']);
 const tied=similarWhiskies(source,buildSimilarityIndex([bottle('z'),bottle('y')].map(b=>({...b,name:'same'}))));
 assert.deepEqual(tied.map(x=>x.id),['y','z']);
 const opposite=bottle('opposite',20,0,1);
 assert.ok(similarWhiskies(source,buildSimilarityIndex([bottle('match'),opposite]))[0].similarity > similarWhiskies(source,buildSimilarityIndex([opposite]))[0].similarity);
});
test('thin source is shrunk toward the pooled phase prior; thin, missing, invalid and empty candidates excluded',()=>{
 const source=bottle('thin-source',1,1,0),thick=bottle('thick',100,.1,.8);
 const partial=bottle('missing');partial.phases.finish.total=0;for(const f of FAMILIES)partial.phases.finish.families[f]=0;
 const invalid=bottle('invalid');invalid.phases.nose.families.peaty=99;
 const rows=[thick,bottle('thin',9),bottle('empty',0),partial,invalid];
 const index=buildSimilarityIndex(rows);
 const rate=smoothedRates(source,index)[0][FAMILIES.indexOf('peaty')];
 assert.ok(rate<1 && rate>index.prior[0][2]);
 assert.deepEqual(similarWhiskies(source,index).map(x=>x.id),['thick']);
 assert.deepEqual(similarWhiskies(bottle('empty-source',0),index),[]);
});
test('redirect chains exclude canonical self and retired candidates; cycles and oversized chains fail closed',()=>{
 const redirects=new Map([['old','older'],['older','canonical']]);
 assert.equal(resolveSimilarityId('old',redirects),'canonical');
 assert.deepEqual(similarWhiskies(bottle('old'),buildSimilarityIndex([bottle('canonical'),bottle('old'),bottle('other')],redirects),redirects).map(x=>x.id),['other']);
 assert.equal(resolveSimilarityId('a',new Map([['a','b'],['b','a']])) ,null);
 assert.equal(resolveSimilarityId('0',new Map(Array.from({length:65},(_,i)=>[String(i),String(i+1)]))),null);
});
test('reason uses strongest shared observed families, fixed family ties, never prior-only evidence',()=>{
 const source=bottle('source');const result=similarWhiskies(source,buildSimilarityIndex([bottle('match')]))[0];
 assert.equal(result.reason,'Heavy on peat smoke and fruit, like this one.');
 const tie=bottle('tie',20,.5,.5);
 assert.equal(similarWhiskies(tie,buildSimilarityIndex([bottle('match',20,.5,.5)]))[0].reason,'Heavy on fruit and peat smoke, like this one.');
 assert.deepEqual(similarWhiskies(bottle('peat',20,1,0),buildSimilarityIndex([bottle('fruit',20,0,1)])),[]);
});
test('one bounded query per bundle hash and pool, concurrent sharing, invalidation, retry on failure',async()=>{
 const read=createSimilarityCache(),pool={} as Pool;let queries=0,fail=false;
 const client={query:async(sql:string)=>{queries++;assert.match(sql,/LIMIT 2001/);assert.ok(!sql.includes('catalog_review'));if(fail)throw Error('test');return {rows:[]};}} as unknown as PoolClient;
 await Promise.all([read(pool,client,'a'),read(pool,client,'a')]);assert.equal(queries,1);
 await read(pool,client,'b');assert.equal(queries,2);
 fail=true;await assert.rejects(read(pool,client,'c'));fail=false;await read(pool,client,'c');assert.equal(queries,4);
 await read({} as Pool,client,'c');assert.equal(queries,5);
});
test('section omitted below two results; rows link to canonical bottles with known-only meta and compact prints',()=>{
 const rows=similarWhiskies(bottle('source'),buildSimilarityIndex([bottle('a'),bottle('b')]));
 assert.equal(renderToStaticMarkup(createElement(SimilarWhiskies,{rows:[]})),'');
 assert.equal(renderToStaticMarkup(createElement(SimilarWhiskies,{rows:rows.slice(0,1)})),'');
 const html=renderToStaticMarkup(createElement(SimilarWhiskies,{rows}));
 assert.match(html,/Whiskeys like this one/);assert.match(html,/href="\/whisky\/a"/);assert.match(html,/Heavy on peat smoke and fruit, like this one/);
 assert.ok(!html.includes('print-label'));assert.ok(!html.includes('undefined'));assert.ok(!html.includes('No age statement'));
});
test('palate and finish affect scoring independently; absent source phases do not invent observations',()=>{
 const source=bottle('source',20,1,0),good=bottle('good',20,1,0),bad=bottle('bad',20,1,0);
 for(const p of ['palate','finish'] as const){bad.phases[p].families.peaty=0;bad.phases[p].families.fruity=20;}
 const result=similarWhiskies(source,buildSimilarityIndex([good,bad]));
 assert.deepEqual(result.map(x=>x.id),['good','bad']);assert.ok(result[0].similarity>result[1].similarity);
 for(const p of ['palate','finish'] as const){source.phases[p].total=0;source.phases[p].families.peaty=0;}
 const noseOnly=similarWhiskies(source,buildSimilarityIndex([good,bad]));assert.equal(noseOnly[0].similarity,noseOnly[1].similarity);
});
test('real PG compact query: canonical candidates, warm cache, bundle invalidation, bounded 705-bottle workload', {skip:!process.env.TEST_DATABASE_URL},async()=>{
 const {Pool}=await import('pg');
 const {initialize}=await import('../src/lib/store.ts');
 const {importCatalog}=await import('../src/lib/catalog-import.ts');
 const {syntheticCatalog}=await import('./support/catalog-fixture.ts');
 const {readWhisky}=await import('../src/lib/whisky-data.ts');
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL});
 const schema=`similarity_test_${process.pid}`;await admin.query(`CREATE SCHEMA ${schema}`);
 const url=new URL(process.env.TEST_DATABASE_URL!);url.searchParams.set('options',`-c search_path=${schema}`);
 const pool=new Pool({connectionString:url.toString(),max:3,query_timeout:2500,connectionTimeoutMillis:1500});
 try{
  await initialize(pool,'');await importCatalog(pool,await syntheticCatalog());
  await pool.query(`INSERT INTO catalog_expression SELECT 'candidate-'||lpad(i::text,3,'0'),'Synthetic '||i,
   'synthetic '||i,age_status,age_years,producer_summary,aliases,card,profile,review_count
   FROM catalog_expression CROSS JOIN generate_series(1,704) i WHERE expression_id='fixture-expression-a'`);
  await pool.query("INSERT INTO catalog_redirect VALUES ('expression','candidate-001','candidate-002','synthetic')");
  const first=await readWhisky(pool,'fixture-old-a');assert.equal(first.state,'ready');if(first.state!=='ready')return;
  assert.equal(first.whisky.id,'fixture-expression-a');assert.equal(first.whisky.related?.length,5);
  assert.ok(first.whisky.related!.every(r=>r.id!=='candidate-001' && r.id!=='fixture-expression-a'));
  let count=0;const client=await pool.connect(),read=createSimilarityCache();
  const instrumented={query:async(sql:string,args:unknown[])=>{count++;const start=performance.now();const result=await client.query(sql,args);const ms=performance.now()-start;const bytes=Buffer.byteLength(JSON.stringify(result.rows));
    assert.ok(ms<2000);assert.ok(bytes<2_000_000);console.log(JSON.stringify({syntheticCatalogRows:705,canonicalRows:result.rows.length,queryMs:Math.round(ms),transferBytes:bytes}));return result;}} as unknown as PoolClient;
  try{const a=await read(pool,instrumented,'a');await read(pool,instrumented,'a');assert.equal(count,1);
   assert.equal(a.bottles.length,704);await pool.query("UPDATE catalog_expression SET review_count=0,profile=jsonb_set(profile,'{fingerprints}','[]'::jsonb) WHERE expression_id='candidate-003'");
   // Restore a valid empty profile rather than inventing absent phases.
   const empty=await syntheticCatalog(0,false);const b=JSON.parse(empty.bundleText);
   await pool.query("UPDATE catalog_expression SET profile=$1::jsonb WHERE expression_id='candidate-003'",[JSON.stringify({fingerprints:b.fingerprints,ratings:[]})]);
   const changed=await read(pool,instrumented,'b');assert.equal(count,2);
   assert.ok(similarWhiskies({...first.whisky,meta:[]},changed).every(r=>r.id!=='candidate-003'));
  }finally{client.release();}
 }finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
});
test('catalog cap fails closed before projecting unbounded rows',async()=>{
 const read=createSimilarityCache();
 const client={query:async()=>({rows:Array.from({length:2001},()=>({}))})} as unknown as PoolClient;
 await assert.rejects(read({} as Pool,client,'oversized'),/too large/);
});
