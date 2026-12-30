import assert from 'node:assert/strict';
import {test} from 'node:test';
import {Pool} from 'pg';
import {initialize} from '../src/lib/store.ts';
import {importCatalog} from '../src/lib/catalog-import.ts';
import {syntheticCatalog} from './support/catalog-fixture.ts';
import {readCatalog,encodeCatalogCursor,decodeCatalogCursor} from '../src/lib/catalog-reader.ts';
import {catalogInput,catalogFrom,catalogUrl,catalogPosition} from '../src/lib/catalog-navigation.ts';
import {closeNameDistance,distanceAtMostTwo} from '../src/lib/catalog-search.ts';
const real={skip:!process.env.TEST_DATABASE_URL};let serial=0;
async function database(run:(pool:Pool)=>Promise<void>){
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL}),schema=`browse_test_${process.pid}_${serial++}`;await admin.query(`CREATE SCHEMA ${schema}`);const url=new URL(process.env.TEST_DATABASE_URL!);url.searchParams.set('options',`-c search_path=${schema}`);const pool=new Pool({connectionString:url.toString(),max:3,query_timeout:2500,connectionTimeoutMillis:1500});
 try{await initialize(pool,'');await importCatalog(pool,await syntheticCatalog());await pool.query('DELETE FROM catalog_alias');
  const original=(await pool.query('SELECT card,profile FROM catalog_expression')).rows[0];await pool.query('DELETE FROM catalog_review');await pool.query('DELETE FROM catalog_release');await pool.query('DELETE FROM catalog_expression');
  const names=['Lagavulin 16','Lagavulin 8','Lagavulin Distillers Edition','Old Lagavulin 16 Cask','Mystery Bottle','Café Oak','100% Oak','Under_score','Back\\slash',...Array.from({length:55},(_,i)=>`Reserve ${String(i).padStart(2,'0')}`)];
  for(let i=0;i<names.length;i++){
   const id=`synthetic-${String(i).padStart(3,'0')}`,name=names[i],producer=i===4?'Lagavulin Works':i===5?'ＦＩＸＴＵＲＥ Works':'Synthetic Producer',card={...original.card,display_name:name,producers:[{display_name:producer,role:'distiller'}]};
   await pool.query('INSERT INTO catalog_expression VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)',[id,name,name.normalize('NFKC').toLowerCase(),'stated',12,producer,'[]',card,original.profile,i<9?10:3]);
  }
  await pool.query("INSERT INTO catalog_alias VALUES(1,'lagavulin 16 alias','synthetic-004','Lagavulin 16 alias',NULL)");await run(pool);
 }finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
}
const discover=(params:Record<string,string>={})=>catalogInput(params);
const search=(q:string)=>catalogInput({q},'search');
test('bounded token typo fallback keeps numeric ages exact and rejects nonsense/literal wildcards',()=>{
 assert.equal(distanceAtMostTwo('lagavulin','lagavlin'),1);assert.equal(distanceAtMostTwo('oak','qwerty'),3);
 assert.equal(closeNameDistance(['lagavlin','16'],'lagavulin 16'),1);assert.equal(closeNameDistance(['lagavlin','16'],'lagavulin 8'),null);
 assert.equal(closeNameDistance(['qwertyuiop'],'lagavulin 16'),null);assert.equal(closeNameDistance(['%'],'lagavulin 16'),null);
});
test('catalog origins preserve view params and scroll but never redirect outside catalog',()=>{
 const input=discover({family:'peaty',sort:'a-z',after:'abc'}),url=catalogUrl(input)+'#row=synthetic-1&y=450';assert.equal(catalogFrom(url),url);assert.deepEqual(catalogPosition('#row=synthetic-1&y=450'),{row:'synthetic-1',y:450});
 assert.equal(catalogFrom('/search?q=Oak#catalog-row-synthetic-1'),'/search?q=Oak#catalog-row-synthetic-1');
 for(const bad of ['https://evil.invalid','//evil.invalid','/\\evil.invalid','/whisky/a','/search/other','/api/health',null,['/']])assert.equal(catalogFrom(bad),'/');
 assert.equal(catalogInput({q:'a'.repeat(257)},'search').q,'');assert.equal(catalogInput({after:'a'.repeat(1201)}).after,'!');assert.equal(catalogFrom('/search?q='),'/');
});
test('cursor is bounded and bound to sort,filter and catalog generation',()=>{
 const input=discover(),row={expression_id:'one',name_key:'oak',review_count:12};const cursor=encodeCatalogCursor(row,'hash',input);assert.ok(decodeCatalogCursor(cursor,'hash',input));
 for(const value of ['!',cursor+'=',cursor.slice(0,-1),'a'.repeat(1201)])assert.equal(decodeCatalogCursor(value,'hash',input),null);
 assert.equal(decodeCatalogCursor(cursor,'changed',input),null);assert.equal(decodeCatalogCursor(cursor,'hash',discover({sort:'a-z'})),null);
});
test('PG matching ranks exact,prefix,name-token,alias/producer and treats wildcards literally',real,async()=>database(async pool=>{
 const result=await readCatalog(pool,search('  LAGAVULIN   16  '));assert.equal(result.state,'ready');if(result.state!=='ready')return;
 assert.deepEqual(result.rows.map(x=>x.name),['Lagavulin 16','Old Lagavulin 16 Cask','Mystery Bottle']);
 const variants=await readCatalog(pool,search('lagavulin'));assert.equal(variants.state,'ready');if(variants.state==='ready')assert.equal(new Set(variants.rows.map(x=>x.id)).size,5);
 for(const [q,name] of [['%','100% Oak'],['_','Under_score'],['\\','Back\\slash'],['Cafe\u0301','Café Oak'],['ｆｉｘｔｕｒｅ','Café Oak']]){const r=await readCatalog(pool,search(q));assert.equal(r.state,'ready');if(r.state==='ready')assert.ok(r.rows.some(x=>x.name===name));}
 const typo=await readCatalog(pool,search('lagavlin 16'));assert.equal(typo.state,'ready');if(typo.state==='ready'){assert.equal(typo.closeNames,true);assert.ok(typo.rows.some(x=>x.name==='Lagavulin 16'));assert.ok(!typo.rows.some(x=>x.name==='Lagavulin 8'));}
 const none=await readCatalog(pool,search('qwertyuiopnomatch'));assert.equal(none.state,'ready');if(none.state==='ready')assert.equal(none.rows.length,0);
 const capped=await readCatalog(pool,search('Reserve'));assert.equal(capped.state,'ready');if(capped.state==='ready'){assert.equal(capped.rows.length,25);assert.equal(capped.capped,true);}
}));
test('PG keyset traversal has no gaps/duplicates through ties; altered anchors reset safely',real,async()=>database(async pool=>{
 for(const sort of ['most-tasted','a-z']){
  const expected=(await pool.query(`SELECT expression_id FROM catalog_expression ORDER BY ${sort==='a-z'?'':'review_count DESC,'}name_key COLLATE "C",expression_id COLLATE "C"`)).rows.map(x=>x.expression_id),seen:string[]=[];let after='';
  do{const r=await readCatalog(pool,discover({sort,after}));assert.equal(r.state,'ready');if(r.state!=='ready')throw new Error('Catalog unavailable');assert.ok(r.rows.length<=20);seen.push(...r.rows.map(x=>x.id));after=r.nextCursor??'';}while(after);
  assert.deepEqual(seen,expected);assert.equal(new Set(seen).size,seen.length);
 }
 const first=await readCatalog(pool,discover());assert.equal(first.state,'ready');if(first.state!=='ready')return;
 const bad=JSON.parse(Buffer.from(first.nextCursor!,'base64url').toString());bad.n+=100;
 const tampered=await readCatalog(pool,discover({after:Buffer.from(JSON.stringify(bad)).toString('base64url')}));assert.deepEqual(tampered,{...first,restarted:true});
 const family=await readCatalog(pool,discover({family:'peaty'}));assert.equal(family.state,'ready');if(family.state==='ready')assert.equal(family.rows.length,20);
 const empty=await readCatalog(pool,discover({family:'floral'}));assert.equal(empty.state,'ready');if(empty.state==='ready')assert.equal(empty.rows.length,0);
}));
test('PG read plan fetches profiles only for page ids and never reads review docs; timeout is safe',real,async()=>database(async pool=>{
 const seen:{sql:string;params:unknown[]}[]=[];const original=pool.connect.bind(pool);
 const wrapped={connect:async()=>{const client=await original(),query=client.query.bind(client);return {query:(sql:string,params:unknown[]=[])=>{seen.push({sql,params});return query(sql,params);},release:(failed:boolean)=>client.release(failed)};}} as unknown as Pool;
 assert.equal((await readCatalog(wrapped,discover())).state,'ready');
 assert.equal(seen.filter(x=>x.sql.includes('card,profile')).length,1);assert.ok((seen.find(x=>x.sql.includes('card,profile'))!.params[0] as string[]).length<=20);assert.ok(!seen.some(x=>x.sql.includes('catalog_review')));
 const lock=await pool.connect();await lock.query('BEGIN');await lock.query('LOCK catalog_expression IN ACCESS EXCLUSIVE MODE');
 try{const start=Date.now();assert.deepEqual(await readCatalog(pool,discover()),{state:'error'});assert.ok(Date.now()-start<3500);}finally{await lock.query('ROLLBACK');lock.release();}
 assert.equal((await readCatalog(pool,discover())).state,'ready');await pool.query('DELETE FROM catalog_meta');assert.deepEqual(await readCatalog(pool,discover()),{state:'not_loaded'});
}));

test('PG cursor reset is explicit for invalid, stale and removed anchors, including empty filters',real,async()=>database(async pool=>{
 const first=await readCatalog(pool,discover());assert.equal(first.state,'ready');if(first.state!=='ready')return;assert.equal(first.restarted,false);
 const stale=JSON.parse(Buffer.from(first.nextCursor!,'base64url').toString());stale.hash='old-generation';
 for(const after of ['!', 'a'.repeat(1201), Buffer.from(JSON.stringify(stale)).toString('base64url')]){const r=await readCatalog(pool,discover({after}));assert.equal(r.state,'ready');if(r.state==='ready'){assert.equal(r.restarted,true);assert.deepEqual(r.rows,first.rows);}}
 const next=await readCatalog(pool,discover({after:first.nextCursor!}));assert.equal(next.state,'ready');if(next.state==='ready'){assert.equal(next.restarted,false);assert.ok(!next.rows.some(x=>first.rows.some(y=>x.id===y.id)));}
 const last=(await pool.query('SELECT expression_id,name_key,review_count FROM catalog_expression ORDER BY review_count ASC,name_key COLLATE \"C\" DESC,expression_id COLLATE \"C\" DESC LIMIT 1')).rows[0];const hash=JSON.parse(Buffer.from(first.nextCursor!,'base64url').toString()).hash;const exhausted=await readCatalog(pool,discover({after:encodeCatalogCursor(last,hash,discover())}));assert.equal(exhausted.state,'ready');if(exhausted.state==='ready'){assert.equal(exhausted.restarted,false);assert.equal(exhausted.rows.length,0);}
 const empty=await readCatalog(pool,discover({family:'floral',after:'!'}));assert.equal(empty.state,'ready');if(empty.state==='ready'){assert.equal(empty.restarted,true);assert.equal(empty.rows.length,0);}
 const anchor=JSON.parse(Buffer.from(first.nextCursor!,'base64url').toString());await pool.query('DELETE FROM catalog_expression WHERE expression_id=$1',[anchor.id]);const removed=await readCatalog(pool,discover({after:first.nextCursor!}));assert.equal(removed.state,'ready');if(removed.state==='ready')assert.equal(removed.restarted,true);
}));
test('PG all-zero family evidence remains listable but is excluded from every family filter',real,async()=>database(async pool=>{
 const profile=(await pool.query("SELECT profile FROM catalog_expression WHERE expression_id='synthetic-000'")).rows[0].profile;for(const fp of profile.fingerprints)fp.concept_counts=[];
 await pool.query("UPDATE catalog_expression SET profile=$1 WHERE expression_id='synthetic-000'",[profile]);
 const plain=await readCatalog(pool,discover());assert.equal(plain.state,'ready');if(plain.state==='ready')assert.ok(plain.rows.some(x=>x.id==='synthetic-000'));
 for(const family of ['fruity','floral','peaty','cereal','woody','feinty','spicy','sulphury']){const r=await readCatalog(pool,discover({family}));assert.equal(r.state,'ready');if(r.state==='ready')assert.ok(!r.rows.some(x=>x.id==='synthetic-000'));}
}));
