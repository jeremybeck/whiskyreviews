import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Pool} from 'pg';
import {initialize,PostgresStore} from '../src/lib/store.ts';
import {importCatalog} from '../src/lib/catalog-import.ts';
import {syntheticCatalog} from './support/catalog-fixture.ts';
import {saveTasting,deleteTasting} from '../src/lib/tasting-store.ts';
import {readFriends} from '../src/lib/friends-store.ts';
import {friendPhases,combinePhases,qualifiesPlot,ratingTenths,safeFriendName,friendInitials,sharedWords,plotTwist} from '../src/lib/friends.ts';
import {blankPicks,blankWords} from '../src/lib/tasting-contract.ts';
import type {Concept} from '../src/lib/whisky-data.ts';
const concepts:Concept[]=[{concept_id:'peaty',label:'Peaty',family:'peaty',level:'family',parent_id:null},{concept_id:'smoke',label:'Smoke',family:'peaty',level:'descriptor',parent_id:'peaty'}];
test('combined phase integers deduplicate ancestry per friend and keep exact denominators',()=>{
 const rows=[{picks:{...blankPicks(),palate:['smoke','peaty']}},{picks:{...blankPicks(),palate:['smoke']}}];
 const f=friendPhases(rows,concepts);assert.equal(f.palate.total,2);assert.equal(f.palate.families.peaty,2);assert.equal(f.palate.notes.find(n=>n.id==='smoke')?.count,2);
 const r=friendPhases([{picks:{...blankPicks(),palate:['smoke']}}],concepts),combined=combinePhases(r,f);assert.equal(combined.palate.total,3);assert.equal(combined.palate.families.peaty,3);assert.equal(combined.palate.notes.find(n=>n.id==='smoke')?.count,3);assert.equal(combined.nose.total,0);assert.equal(combined.nose.families.peaty,0);const huge={...r,palate:{...r.palate,total:Number.MAX_SAFE_INTEGER}};assert.throws(()=>combinePhases(huge,f),/too large/);
 for(const x of [0,39])assert.equal(qualifiesPlot(100,100,100-x,100),false);assert.equal(qualifiesPlot(100,100,60,100),true);assert.equal(qualifiesPlot(0,2,40,100),true);assert.equal(qualifiesPlot(1,1,0,10),false);assert.equal(qualifiesPlot(2,2,0,0),false);
 assert.equal(qualifiesPlot(9007199254740991,9007199254740991,3,5),true);
});
test('friend ratings round half-up with integer sums; names and shared words never expose emails',()=>{
 assert.equal(ratingTenths(33,2),83);assert.equal(ratingTenths(32,2),80);assert.equal(ratingTenths(17,1),85);assert.equal(ratingTenths(0,0),0);
 for(const x of [null,undefined,'','a@example.test'])assert.equal(safeFriendName(x),'Whisky friend');assert.equal(friendInitials('Sam Example'),'SE');assert.equal(sharedWords('Synthetic a@example.test marker'),'Synthetic [email hidden] marker');
});
test('phase denominators exclude empty picks and Plot twist gates use the phase counts',()=>{
 const noseOnly={picks:{...blankPicks(),nose:['smoke']}},palateOnly={picks:{...blankPicks(),palate:['smoke']}},empty={picks:blankPicks()};
 const reddit=friendPhases(Array.from({length:10},(_,i)=>({picks:{...blankPicks(),palate:[i<6?'smoke':'other']}})),concepts);
 const one=friendPhases([palateOnly,...Array(10).fill(noseOnly),empty],concepts);
 assert.equal(one.palate.total,1);assert.equal(one.nose.total,10);assert.equal(one.finish.total,0);assert.equal(plotTwist(reddit,one),null);
 const two=friendPhases([palateOnly,palateOnly,...Array(10).fill(noseOnly),empty],concepts);
 const twist=plotTwist(reddit,two);assert.ok(twist);assert.equal(twist.phase,'palate');assert.equal(twist.friendTotal,2);assert.equal(twist.friendN,2);assert.equal(twist.redditTotal,10);assert.equal(twist.redditN,6);
 const below=friendPhases(Array.from({length:100},(_,i)=>({picks:{...blankPicks(),palate:[i<61?'smoke':'other']}})),concepts);
 assert.equal(plotTwist(below,two),null);
 const noPalate=friendPhases(Array(10).fill(noseOnly),concepts);assert.equal(plotTwist(reddit,noPalate),null);
});
test('shared words handles a long run of at signs without blocking',()=>{
 const start=performance.now();assert.equal(sharedWords('@'.repeat(2000)),'@'.repeat(1000));assert.ok(performance.now()-start<50);
 for(const value of ['a@example.test','first.last+tag@sub.example.test','<a@example.test>'])assert.ok(sharedWords(value).includes('[email hidden]'));
});
test('friends reads exclude own/revoked/other-bottle/private data; follow redirects, page and delete immediately',{skip:!process.env.TEST_DATABASE_URL},async()=>{
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL}),schema=`friends_test_${process.pid}`;await admin.query(`CREATE SCHEMA ${schema}`);const pool=new Pool({connectionString:process.env.TEST_DATABASE_URL,options:`-c search_path=${schema}`});
 try{await initialize(pool,'viewer@example.test,sam@example.test,lena@example.test');await importCatalog(pool,await syntheticCatalog());const store=new PostgresStore(pool);
  for(const [id,email,displayName] of [['v','viewer@example.test','Viewer'],['s','sam@example.test','Sam Example'],['l','lena@example.test','lena@example.test'],['revoked','revoked@example.test','Removed']])await store.saveMember({googleId:id,email,displayName});
  const input={expressionId:'fixture-expression-a',releaseId:null,rating:8.5,picks:{...blankPicks(),palate:['peaty.smoky_burnt.smoke']},notes:'',words:{...blankWords(),nose:'Synthetic sam@example.test text'},ontologyVersion:'whiskey-tasting-v1'};
  for(const [member,rating] of [['v',9],['s',8.5],['l',7.5],['revoked',10]] as const)assert.ok((await saveTasting(pool,member,{...input,rating})).ok);
  await pool.query("INSERT INTO tasting(id,member_google_id,expression_id,rating,note,updated_at) VALUES('old','s','fixture-old-a',1,$1,'2020-01-01'),('other-bottle','s','some-other-bottle',1,$1,now())",[JSON.stringify({...blankWords(),nose:'PRIVATE OTHER BOTTLE'})]);
  await pool.query("INSERT INTO favorite VALUES('s','PRIVATE_FAVORITE',now()); INSERT INTO wishlist VALUES('s','PRIVATE_WISHLIST',now())");
  const first=await readFriends(pool,'v','fixture-old-a');assert.ok(first.ok);if(!first.ok)return;assert.equal(first.value.total,2);assert.equal(first.value.ratingTenths,80);assert.deepEqual(new Set(first.value.rows.map(r=>r.name)),new Set(['Sam Example','Whisky friend']));assert.equal(first.value.phases.palate.families.peaty,2);assert.equal(first.value.phases.palate.total,2);assert.equal(first.value.phases.nose.total,0);assert.equal(first.value.pagePhases.nose.total,0);assert.equal(first.value.next,null);
  await pool.query("UPDATE tasting_pick SET phase='nose' WHERE tasting_id=(SELECT id FROM tasting WHERE member_google_id='l' AND expression_id='fixture-expression-a')");
  const mixed=await readFriends(pool,'v','fixture-expression-a');assert.ok(mixed.ok);if(mixed.ok){assert.equal(mixed.value.total,2);assert.equal(mixed.value.phases.palate.total,1);assert.equal(mixed.value.phases.nose.total,1);assert.equal(mixed.value.phases.finish.total,0);assert.equal(mixed.value.pagePhases.palate.total,1);}
  assert.doesNotMatch(JSON.stringify(first),/@|PRIVATE_|Removed|viewer|google_id|member_google_id|"email":/i);
  assert.equal((await readFriends(pool,'missing','fixture-expression-a')).ok,false);
  for(let i=0;i<11;i++){const email=`extra${i}@example.test`,id=`extra${i}`;await pool.query('INSERT INTO allowlist(email) VALUES($1)',[email]);await store.saveMember({googleId:id,email,displayName:`Extra ${i}`});await saveTasting(pool,id,input);}
  const page=await readFriends(pool,'v','fixture-expression-a');assert.ok(page.ok);if(!page.ok)return;assert.equal(page.value.rows.length,10);assert.equal(page.value.total,13);assert.ok(page.value.next);const next=await readFriends(pool,'v','fixture-expression-a',page.value.next!);assert.ok(next.ok);if(next.ok){assert.equal(next.value.rows.length,3);assert.equal(new Set([...page.value.rows,...next.value.rows].map(r=>r.id)).size,13);}
  await deleteTasting(pool,'l','fixture-expression-a');const deleted=await readFriends(pool,'v','fixture-expression-a');assert.ok(deleted.ok);if(deleted.ok)assert.equal(deleted.value.total,12);
 }finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
});
