import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Pool} from 'pg';
import {initialize} from '../src/lib/store.ts';
import {importCatalog,assertUserReferenceRegistry} from '../src/lib/catalog-import.ts';
import {syntheticCatalog} from './support/catalog-fixture.ts';
import {readTastingContext,saveTasting,deleteTasting,recentTastingChoices} from '../src/lib/tasting-store.ts';
import {validateTasting,draftFromContext,blankPicks,blankWords,type TastingInput,type TastingContext} from '../src/lib/tasting-contract.ts';
import {checkTastingOrigin,tastingBody,tastingRateLimiter,HttpFault} from '../src/lib/tasting-http.ts';
const input=():TastingInput=>({expressionId:'fixture-old-a',releaseId:'fixture-release-a',rating:8.5,picks:{...blankPicks(),nose:['peaty.smoky_burnt.smoke']},notes:'',words:{...blankWords(),nose:'Synthetic note'},ontologyVersion:'whiskey-tasting-v1'});
test('strict payload: rating half points, limits, known shape and no forged member/id fields',()=>{
 assert.equal(validateTasting(input()).ok,true);
 for(const rating of [0,10.5,3.25,NaN,'8.5'])assert.deepEqual(validateTasting({...input(),rating}),{ok:false,error:'INVALID_RATING'});
 for(const picks of [{nose:[],palate:[]},{...blankPicks(),nose:Array(7).fill('x')},{...blankPicks(),nose:['x','x']}])assert.equal(validateTasting({...input(),picks}).ok,false);
 assert.deepEqual(validateTasting({...input(),words:{...blankWords(),finish:'x'.repeat(1001)}}),{ok:false,error:'NOTE_TOO_LONG'});
 assert.deepEqual(validateTasting({...input(),member_google_id:'someone-else'}),{ok:false,error:'INVALID_INPUT'});
});
test('origin, content type, streamed size and bounded per-member rate checks',async()=>{
 const request=(origin:string,type='application/json')=>new Request('http://localhost/api/tastings',{method:'POST',headers:{origin,'content-type':type},body:'{}'});
 checkTastingOrigin(request('https://drammerly.example'),'https://drammerly.example');
 assert.throws(()=>checkTastingOrigin(request('https://external.invalid'),'https://drammerly.example'),e=>e instanceof HttpFault&&e.status===403);
 assert.throws(()=>checkTastingOrigin(request('http://localhost','text/plain'),undefined));
 assert.deepEqual(await tastingBody(request('http://localhost')),{});
 await assert.rejects(tastingBody(new Request('http://localhost',{method:'POST',body:'x'.repeat(32769)})),e=>e instanceof HttpFault&&e.status===413);
 await assert.rejects(tastingBody(new Request('http://localhost',{method:'POST',body:'not-json'})),e=>e instanceof HttpFault&&e.status===400);
 const allow=tastingRateLimiter();for(let i=0;i<60;i++)assert.equal(allow('a',0),true);assert.equal(allow('a',0),false);assert.equal(allow('b',0),true);assert.equal(allow('a',60000),true);
});
let serial=0;const real={skip:!process.env.TEST_DATABASE_URL};
async function database(run:(pool:Pool)=>Promise<void>){
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL}),schema=`write_test_${process.pid}_${serial++}`;await admin.query(`CREATE SCHEMA ${schema}`);
 const url=new URL(process.env.TEST_DATABASE_URL!);url.searchParams.set('options',`-c search_path=${schema}`);const pool=new Pool({connectionString:url.toString(),max:3});
 try{await initialize(pool,'');await importCatalog(pool,await syntheticCatalog());await run(pool);}finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
}
test('migration runs twice without touching saved rows; registry covers both catalog references',real,async()=>database(async pool=>{
 const saved=await saveTasting(pool,'member-a',input());assert.equal(saved.ok,true);
 const before=(await pool.query('SELECT * FROM tasting')).rows;await initialize(pool,'');assert.deepEqual((await pool.query('SELECT * FROM tasting')).rows,before);
 const c=await pool.connect();try{await assertUserReferenceRegistry(c);await assert.rejects(assertUserReferenceRegistry(c,[]),/USER_REFERENCE_REGISTRY_INCOMPLETE/);}finally{c.release();}
 await assert.rejects(importCatalog(pool,await syntheticCatalog(),{userReferences:[]}),/USER_REFERENCE_REGISTRY_INCOMPLETE/);
 assert.equal((await importCatalog(pool,await syntheticCatalog())).result,'unchanged');
 await assert.rejects(pool.query("INSERT INTO tasting(id,member_google_id,expression_id,release_id,rating,note,created_at,updated_at) VALUES('bad','b','e',NULL,3.25,'{}',now(),now())"));
}));
test('canonical upsert preserves identity, distinct phases/words/release; concurrent duplicate is an edit',real,async()=>database(async pool=>{
 const [a,b]=await Promise.all([saveTasting(pool,'member-a',input()),saveTasting(pool,'member-a',{...input(),expressionId:'fixture-expression-a',rating:9})]);
 assert.ok(a.ok&&b.ok);if(!a.ok||!b.ok)return;assert.equal(a.value.id,b.value.id);assert.equal(a.value.expressionId,'fixture-expression-a');assert.equal((await pool.query('SELECT count(*) FROM tasting')).rows[0].count,'1');
 const loaded=await readTastingContext(pool,'member-a','fixture-old-a');assert.ok(loaded.ok);if(!loaded.ok)return;
 assert.deepEqual(loaded.value.own?.words,input().words);assert.deepEqual(loaded.value.own?.picks,input().picks);assert.equal(loaded.value.own?.releaseId,'fixture-release-a');
 const edit=await saveTasting(pool,'member-a',{...input(),rating:1,picks:{...blankPicks(),finish:['peaty']},words:blankWords(),releaseId:null});assert.ok(edit.ok);if(edit.ok)assert.equal(edit.value.id,a.value.id);
 const current=await readTastingContext(pool,'member-a','fixture-expression-a');if(current.ok){assert.equal(current.value.own?.rating,1);assert.deepEqual(current.value.own?.picks,{...blankPicks(),finish:['peaty']});}
}));
test('another member cannot read, edit or delete the author record; delete cascades picks',real,async()=>database(async pool=>{
 const a=await saveTasting(pool,'member-a',input());assert.ok(a.ok);if(!a.ok)return;
 const other=await readTastingContext(pool,'member-b','fixture-expression-a');assert.ok(other.ok);if(other.ok)assert.equal(other.value.own,null);
 await deleteTasting(pool,'member-b','fixture-expression-a');assert.equal((await pool.query('SELECT count(*) FROM tasting')).rows[0].count,'1');
 const b=await saveTasting(pool,'member-b',{...input(),rating:2});assert.ok(b.ok);if(b.ok)assert.notEqual(b.value.id,a.value.id);
 const stillA=await readTastingContext(pool,'member-a','fixture-expression-a');if(stillA.ok)assert.equal(stillA.value.own?.rating,8.5);
 await deleteTasting(pool,'member-a','fixture-old-a');assert.equal((await pool.query('SELECT count(*) FROM tasting_pick WHERE tasting_id=$1',[a.value.id])).rows[0].count,'0');
 assert.equal((await pool.query('SELECT count(*) FROM tasting')).rows[0].count,'1');
}));
test('live catalog/ontology validation rolls back failures and preserves previous tasting',real,async()=>database(async pool=>{
 await saveTasting(pool,'member-a',input());const before=JSON.stringify((await pool.query('SELECT * FROM tasting')).rows);
 for(const [data,error] of [[{...input(),ontologyVersion:'stale'},'CATALOG_CHANGED'],[{...input(),expressionId:'missing'},'EXPRESSION_NOT_FOUND'],[{...input(),releaseId:'missing'},'RELEASE_MISMATCH'],[{...input(),picks:{...blankPicks(),nose:['made-up']}},'UNKNOWN_CONCEPT']] as const){assert.deepEqual(await saveTasting(pool,'member-a',data),{ok:false,error});assert.equal(JSON.stringify((await pool.query('SELECT * FROM tasting')).rows),before);}
 await pool.query("INSERT INTO catalog_redirect VALUES('expression','cycle-a','cycle-b','synthetic'),('expression','cycle-b','cycle-a','synthetic')");
 assert.deepEqual(await saveTasting(pool,'member-a',{...input(),expressionId:'cycle-a'}),{ok:false,error:'CATALOG_CONFLICT'});
}));
test('historical user expression and release references follow imported redirects on edit without data loss',real,async()=>database(async pool=>{
 const saved=await saveTasting(pool,'member-a',input());assert.ok(saved.ok);if(!saved.ok)return;
 await pool.query("UPDATE tasting SET expression_id='fixture-old-a'");
 const context=await readTastingContext(pool,'member-a','fixture-expression-a');assert.ok(context.ok);if(context.ok)assert.equal(context.value.own?.id,saved.value.id);
 const edit=await saveTasting(pool,'member-a',{...input(),rating:7});assert.ok(edit.ok);if(edit.ok)assert.equal(edit.value.id,saved.value.id);
 assert.equal((await pool.query('SELECT expression_id FROM tasting')).rows[0].expression_id,'fixture-expression-a');
}));

test('editing projects storage metadata out of the strict API draft',()=>{
 const own={...input(),id:'synthetic-record',createdAt:'2026-12-12T00:00:00Z',updatedAt:'2026-12-12T00:00:00Z'};
 const context:TastingContext={expressionId:input().expressionId,name:'Synthetic Oak',memberKey:'member-a',concepts:[],releases:[],ontologyVersion:input().ontologyVersion,own};
 assert.deepEqual(validateTasting(draftFromContext(context)),{ok:true,value:input()});
});

test('chooser recents contain only the author bottles, aggregate prints and counts',real,async()=>database(async pool=>{
 await saveTasting(pool,'member-a',input());
 const recent=await recentTastingChoices(pool,'member-a');assert.ok(recent.ok);if(recent.ok){assert.equal(recent.value.length,1);assert.equal(recent.value[0].name,'Synthetic Oak');assert.equal(recent.value[0].phases.nose.total,12);assert.ok(!JSON.stringify(recent.value).includes('Synthetic note'));}
 assert.deepEqual(await recentTastingChoices(pool,'member-b'),{ok:true,value:[]});
}));


test('Reveal snapshots commit with own tasting, deduplicate families, replace edited picks and exclude another member',real,async()=>database(async pool=>{
 const other=await saveTasting(pool,'member-b',{...input(),picks:{nose:['peaty'],palate:['peaty'],finish:['peaty']}});assert.ok(other.ok);
 const first=await saveTasting(pool,'member-a',{...input(),picks:{nose:['peaty','peaty.smoky_burnt.smoke'],palate:[],finish:[]}});assert.ok(first.ok);if(!first.ok)return;
 assert.equal(first.value.reveal.before.total,0);assert.equal(first.value.reveal.after.total,1);assert.equal(first.value.reveal.after.counts.nose.peaty,1);assert.equal(first.value.reveal.after.counts.palate.peaty,0);
 const edit=await saveTasting(pool,'member-a',{...input(),picks:blankPicks()});assert.ok(edit.ok);if(!edit.ok)return;
 assert.deepEqual(edit.value.reveal.before,first.value.reveal.after);assert.equal(edit.value.reveal.after.total,1);assert.equal(edit.value.reveal.after.counts.nose.peaty,0);
 const denied=await saveTasting(pool,'member-a',{...input(),picks:{...blankPicks(),nose:['made-up']}});assert.equal(denied.ok,false);
 const again=await saveTasting(pool,'member-a',{...input(),picks:blankPicks()});assert.ok(again.ok);if(again.ok){assert.deepEqual(again.value.reveal.before,edit.value.reveal.after);assert.deepEqual(again.value.reveal.after,edit.value.reveal.after);}
 // Aggregates contain only counts, never another member or words, even when the catalog has twelve Reddit tastings.
 assert.ok(!JSON.stringify(first.value.reveal).includes('member-b'));assert.ok(!JSON.stringify(first.value.reveal).includes('Synthetic note'));
}));
