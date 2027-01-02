import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Pool} from 'pg';
import {validateMemberName,googleDisplayName,nameLength} from '../src/lib/member-name.ts';
import {PostgresStore,initialize} from '../src/lib/store.ts';
import {authCallbacks} from '../src/lib/auth-policy.ts';
import {readNotebookIdentity} from '../src/lib/me-store.ts';
import {syntheticCatalog} from './support/catalog-fixture.ts';
import {importCatalog} from '../src/lib/catalog-import.ts';
import {saveTasting} from '../src/lib/tasting-store.ts';
import {blankPicks,blankWords} from '../src/lib/tasting-contract.ts';
test('display names use trimmed Unicode code points and the approved character policy',()=>{
 for(const name of [' Alex Example ',"O’Example-Smith Jr.",'李 明','Élodie 2','𐐀'.repeat(40),'E\u0301'])assert.equal(validateMemberName({displayName:name}).ok,true,name);
 assert.deepEqual(validateMemberName({displayName:' Alex '}),{ok:true,value:'Alex'});assert.equal(nameLength('𐐀'.repeat(40)),40);
 for(const name of ['','   '])assert.deepEqual(validateMemberName({displayName:name}),{ok:false,error:'NAME_EMPTY'});
 assert.deepEqual(validateMemberName({displayName:'𐐀'.repeat(41)}),{ok:false,error:'NAME_TOO_LONG'});
 for(const name of ['a@example.test','Alex\n','A\tB','A\u200bB','A\u202eB','<script>','Alex😀','A/B','A_B'])assert.deepEqual(validateMemberName({displayName:name}),{ok:false,error:'NAME_CHARACTERS'},name);
 for(const value of [null,[],{},'Alex',{displayName:3},{displayName:'Alex',googleId:'other'},{displayName:'Alex',email:'other@example.test'}])assert.equal(validateMemberName(value).ok,false);
});
test('Google fallback never derives a public name from email or invisible characters',()=>{
 for(const name of [undefined,null,'','a@example.test',' Alex\u200b ','x'.repeat(41)])assert.equal(googleDisplayName(name),'Whisky friend');
 assert.equal(googleDisplayName(' Alex Example '),'Alex Example');
});
test('edited name persists across Google sign-in and JWT refresh; update and print stay member-scoped',{skip:!process.env.TEST_DATABASE_URL},async()=>{
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL}),schema=`me_test_${process.pid}`;await admin.query(`CREATE SCHEMA ${schema}`);
 const pool=new Pool({connectionString:process.env.TEST_DATABASE_URL,options:`-c search_path=${schema}`});
 try{await initialize(pool,'invited@example.test,other@example.test');await importCatalog(pool,await syntheticCatalog());const store=new PostgresStore(pool),cb=authCallbacks(async()=>store);
  const account={provider:'google',type:'oidc',providerAccountId:'member-a'},profile={sub:'member-a',email:'invited@example.test',email_verified:true,name:'Alex'};
  assert.equal(await cb.signIn!({account,profile} as never),true);await store.saveMember({googleId:'member-b',email:'other@example.test',displayName:'Morgan'});
  assert.equal(await store.updateDisplayName('missing','Unclaimed'),false);assert.equal(await store.updateDisplayName('member-a','李 Example'),true);
  assert.equal(await cb.signIn!({account,profile:{...profile,name:'New Google name'}} as never),true);
  const jwt=await cb.jwt!({token:{sub:'member-a',email:profile.email,name:'Stale'}} as never);assert.equal(jwt?.name,'李 Example');assert.equal((await store.member('member-b'))?.displayName,'Morgan');
  const payload={expressionId:'fixture-expression-a',releaseId:null,rating:8,picks:{...blankPicks(),nose:['peaty.smoky_burnt.smoke']},notes:'',words:blankWords(),ontologyVersion:'whiskey-tasting-v1'};
  assert.ok((await saveTasting(pool,'member-a',payload)).ok);
  const a=await readNotebookIdentity(pool,'member-a'),b=await readNotebookIdentity(pool,'member-b');assert.ok(a.ok&&b.ok);if(a.ok&&b.ok){assert.equal(a.value.snapshot.total,1);assert.equal(a.value.ratedCount,1);assert.equal(a.value.snapshot.counts.nose.peaty,1);assert.equal(b.value.snapshot.total,0);assert.equal(b.value.ratedCount,0);}
 }finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
});
