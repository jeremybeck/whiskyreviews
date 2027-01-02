import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Pool} from 'pg';
import {initialize} from '../src/lib/store.ts';
import {syntheticCatalog} from './support/catalog-fixture.ts';
import {importCatalog,assertUserReferenceRegistry,USER_REFERENCES} from '../src/lib/catalog-import.ts';
import {readShelf,readShelfFlags,writeShelf} from '../src/lib/shelf-store.ts';
import {validateShelfWrite,shelfCursor} from '../src/lib/shelf-contract.ts';
import {saveTasting} from '../src/lib/tasting-store.ts';
import {blankPicks,blankWords} from '../src/lib/tasting-contract.ts';
const id='fixture-expression-a',write=(list='favorite',saved=true)=>({expressionId:id,list,saved});
test('Shelf accepts only desired boolean state, known list and exact unforgeable DTO',()=>{
 assert.equal(validateShelfWrite(write()).ok,true);
 for(const x of [null,[],{...write(),list:['favorite']},{...write(),list:'tasting'},{...write(),saved:'true'},{...write(),expressionId:''},{...write(),member_google_id:'other'},{...write(),created_at:'today'}])assert.equal(validateShelfWrite(x).ok,false);
 const cursor={time:'2026-12-31T01:02:03.123456Z',id:'synthetic-id'};assert.deepEqual(shelfCursor(Buffer.from(JSON.stringify(cursor)).toString('base64url')),cursor);
 for(const x of ['not-json',Buffer.from(JSON.stringify({...cursor,time:'yesterday'})).toString('base64url')])assert.throws(()=>shelfCursor(x));
});
let serial=0;const real={skip:!process.env.TEST_DATABASE_URL};
async function database(run:(p:Pool)=>Promise<void>){const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL}),schema=`shelf_test_${process.pid}_${serial++}`;await admin.query(`CREATE SCHEMA ${schema}`);const u=new URL(process.env.TEST_DATABASE_URL!);u.searchParams.set('options',`-c search_path=${schema}`);const p=new Pool({connectionString:u.toString(),max:3});try{await initialize(p,'');await importCatalog(p,await syntheticCatalog());await run(p);}finally{await p.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}}
test('004 reruns without row changes; registry includes both tables and missing registration fails',real,async()=>database(async p=>{
 assert.ok((await writeShelf(p,'member-a',write())).ok);assert.ok((await writeShelf(p,'member-a',write('wishlist'))).ok);
 const before=(await p.query('SELECT * FROM favorite')).rows;await initialize(p,'');assert.deepEqual((await p.query('SELECT * FROM favorite')).rows,before);
 await assertUserReferenceRegistry(p);await assert.rejects(assertUserReferenceRegistry(p,USER_REFERENCES.filter(r=>!['favorite','wishlist'].includes(r.table))),/USER_REFERENCE_REGISTRY_INCOMPLETE/);
 await assert.rejects(importCatalog(p,await syntheticCatalog(),{userReferences:USER_REFERENCES.filter(r=>r.table!=='wishlist')}),/USER_REFERENCE_REGISTRY_INCOMPLETE/);
 assert.equal((await importCatalog(p,await syntheticCatalog())).result,'unchanged');
}));
test('independent favorites and wishlist, idempotent writes, reload and strict member isolation',real,async()=>database(async p=>{
 const a=await writeShelf(p,'member-a',write());assert.deepEqual(a,{ok:true,value:{expressionId:id,favorite:true,wishlist:false}});
 await p.query("UPDATE favorite SET created_at='2026-12-31T00:00:00.123456Z'");const time=(await p.query('SELECT created_at::text AS time FROM favorite')).rows[0].time;await writeShelf(p,'member-a',write());assert.equal((await p.query('SELECT created_at::text AS time FROM favorite')).rows[0].time,time);
 await writeShelf(p,'member-a',write('wishlist'));assert.deepEqual(await readShelfFlags(p,'member-a',id),{ok:true,value:{expressionId:id,favorite:true,wishlist:true}});
 assert.deepEqual(await readShelfFlags(p,'member-b',id),{ok:true,value:{expressionId:id,favorite:false,wishlist:false}});await writeShelf(p,'member-b',write('favorite',false));
 const b=await readShelf(p,'member-b','favorites');assert.ok(b.ok);if(b.ok)assert.equal(b.value.rows.length,0);
 await writeShelf(p,'member-b',write());await writeShelf(p,'member-a',write('favorite',false));assert.deepEqual(await readShelfFlags(p,'member-b',id),{ok:true,value:{expressionId:id,favorite:true,wishlist:false}});
 assert.deepEqual(await writeShelf(p,'member-a',{...write(),expressionId:'missing'}),{ok:false,error:'EXPRESSION_NOT_FOUND'});
}));
test('read follows saved redirects, deduplicates aliases; toggles remove all aliases for this member only',real,async()=>database(async p=>{
 await p.query("INSERT INTO favorite(member_google_id,expression_id) VALUES('member-a','fixture-old-a'),('member-a','fixture-expression-a'),('member-b','fixture-old-a')");
 const flags=await readShelfFlags(p,'member-a','fixture-old-a');assert.ok(flags.ok);if(flags.ok)assert.equal(flags.value.favorite,true);
 const list=await readShelf(p,'member-a','favorites');assert.ok(list.ok);if(list.ok){assert.equal(list.value.rows.length,1);assert.equal(list.value.rows[0].id,id);}
 await writeShelf(p,'member-a',{...write('favorite',false),expressionId:'fixture-old-a'});assert.equal((await p.query("SELECT count(*) FROM favorite WHERE member_google_id='member-a'")).rows[0].count,'0');assert.equal((await p.query("SELECT count(*) FROM favorite WHERE member_google_id='member-b'")).rows[0].count,'1');
 await p.query("INSERT INTO catalog_redirect VALUES('expression','synthetic-cycle-a','synthetic-cycle-b','synthetic'),('expression','synthetic-cycle-b','synthetic-cycle-a','synthetic')");
 assert.deepEqual(await writeShelf(p,'member-a',{...write(),expressionId:'synthetic-cycle-a'}),{ok:false,error:'CATALOG_CONFLICT'});
}));
test('keyset paging retains sub-millisecond timestamps and deterministic ties without truncation',real,async()=>database(async p=>{
 for(let i=0;i<25;i++){const next=`synthetic-page-${String(i).padStart(2,'0')}`;await p.query('INSERT INTO catalog_expression(expression_id,display_name,name_key,age_status,age_years,producer_summary,aliases,card,profile,review_count) SELECT $1,display_name,name_key,age_status,age_years,producer_summary,aliases,card,profile,review_count FROM catalog_expression WHERE expression_id=$2',[next,id]);await p.query("INSERT INTO favorite VALUES('member-a',$1,$2::timestamptz)",[next,`2026-12-31T00:00:00.123${String(100+i).padStart(3,'0')}Z`]);}
 const first=await readShelf(p,'member-a','favorites');assert.ok(first.ok);if(!first.ok)return;assert.equal(first.value.rows.length,20);assert.ok(first.value.next);
 const last=await readShelf(p,'member-a','favorites',first.value.next!);assert.ok(last.ok);if(!last.ok)return;assert.equal(last.value.rows.length,5);assert.equal(new Set([...first.value.rows,...last.value.rows].map(r=>r.id)).size,25);assert.equal(last.value.next,null);
 assert.deepEqual(await readShelf(p,'member-a','favorites','bad'),{ok:false,error:'INVALID_INPUT'});
}));
test('tasting commit atomically fulfils only own wishlist; failed writes keep both data sets',real,async()=>database(async p=>{
 await writeShelf(p,'member-a',write('wishlist'));await writeShelf(p,'member-b',write('wishlist'));
 const input={expressionId:id,releaseId:null,rating:8,picks:blankPicks(),notes:'',words:{...blankWords(),nose:'Synthetic own note'},ontologyVersion:'whiskey-tasting-v1'};
 await p.query("CREATE FUNCTION refuse_delete() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Synthetic injected failure'; END $$");await p.query('CREATE TRIGGER refuse_delete BEFORE DELETE ON wishlist FOR EACH ROW EXECUTE FUNCTION refuse_delete()');
 assert.deepEqual(await saveTasting(p,'member-a',input),{ok:false,error:'UNAVAILABLE'});assert.equal((await p.query('SELECT count(*) FROM tasting')).rows[0].count,'0');assert.equal((await p.query('SELECT count(*) FROM wishlist')).rows[0].count,'2');
 await p.query('DROP TRIGGER refuse_delete ON wishlist');assert.ok((await saveTasting(p,'member-a',input)).ok);const flags=await readShelfFlags(p,'member-a',id);assert.ok(flags.ok);if(flags.ok)assert.equal(flags.value.wishlist,false);
 const other=await readShelf(p,'member-b','diary');assert.ok(other.ok);if(other.ok)assert.equal(other.value.rows.length,0);
 const own=await readShelf(p,'member-a','diary');assert.ok(own.ok);if(own.ok)assert.equal(own.value.rows[0].own?.words.nose,'Synthetic own note');
 const b=await readShelfFlags(p,'member-b',id);assert.ok(b.ok);if(b.ok)assert.equal(b.value.wishlist,true);
}));
