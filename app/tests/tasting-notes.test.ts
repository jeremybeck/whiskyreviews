import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile,readdir} from 'node:fs/promises';
import {Pool} from 'pg';
import {initialize,PostgresStore} from '../src/lib/store.ts';
import {importCatalog,assertUserReferenceRegistry} from '../src/lib/catalog-import.ts';
import {syntheticCatalog} from './support/catalog-fixture.ts';
import {saveTasting,readTastingContext,deleteTasting} from '../src/lib/tasting-store.ts';
import {readShelf} from '../src/lib/shelf-store.ts';
import {readFriends} from '../src/lib/friends-store.ts';
import {readNotebookIdentity} from '../src/lib/me-store.ts';
import {readComparison} from '../src/lib/comparison-store.ts';
import {readPersonal} from '../src/lib/profile-store.ts';
import {validateTasting,blankNotes,blankPicks,blankWords,draftFromContext,MAX_NOTES_CHARS,MAX_TASTING_BYTES,type TastingInput,type TastingContext} from '../src/lib/tasting-contract.ts';
import {restoreTastingDraft,encodeTastingDraft} from '../src/lib/tasting-draft.ts';
const input=():TastingInput=>({expressionId:'fixture-expression-a',releaseId:null,rating:8,notes:'',picks:{...blankPicks(),nose:['peaty']},words:{...blankWords(),nose:'Synthetic public phase words'},ontologyVersion:'whiskey-tasting-v1'});
const context=(own:TastingContext['own']=null):TastingContext=>({expressionId:input().expressionId,name:'Synthetic bottle',memberKey:'owner',ontologyVersion:input().ontologyVersion,concepts:[],releases:[],own});
test('Notes are required, typed, exact-cap code points; strict keys and body cap stay intact',()=>{
 assert.equal(MAX_NOTES_CHARS,2000);assert.equal(MAX_TASTING_BYTES,32768);assert.equal(blankNotes(),'');assert.equal(draftFromContext(context()).notes,'');
 for(const notes of ['', 'x'.repeat(2000),'🧪'.repeat(2000)])assert.equal(validateTasting({...input(),notes}).ok,true);
 for(const notes of ['x'.repeat(2001),'🧪'.repeat(2001)])assert.deepEqual(validateTasting({...input(),notes}),{ok:false,error:'NOTE_TOO_LONG'});
 for(const notes of [null,0,{},[],undefined])assert.deepEqual(validateTasting({...input(),notes}),{ok:false,error:'INVALID_INPUT'});
 const {notes,...old}=input();assert.deepEqual(validateTasting(old),{ok:false,error:'INVALID_INPUT'});
 assert.deepEqual(validateTasting({...input(),member_google_id:'other'}),{ok:false,error:'INVALID_INPUT'});
});
test('pre-Notes v2 device drafts acquire empty Notes without dropping fields; new drafts preserve Notes',()=>{
 const {notes,...old}=input(),legacy=JSON.stringify({version:2,reason:'edit',recordedAt:4000,input:old});
 assert.deepEqual(restoreTastingDraft(legacy,context()),input());
 const rich={...input(),notes:'  Synthetic private Notes\nkept exactly.\t'};
 assert.deepEqual(restoreTastingDraft(encodeTastingDraft(rich,'edit',4000),context()),rich);
 assert.equal(restoreTastingDraft(JSON.stringify({version:2,reason:'edit',recordedAt:4000,input:{...old,forged:'member'}}),context()),null);
});
let serial=0;const real={skip:!process.env.TEST_DATABASE_URL};
async function database(run:(pool:Pool)=>Promise<void>){
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL}),schema=`notes_test_${process.pid}_${serial++}`;await admin.query(`CREATE SCHEMA ${schema}`);
 const pool=new Pool({connectionString:process.env.TEST_DATABASE_URL,options:`-c search_path=${schema}`});
 try{await run(pool);}finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
}
test('006 migrates an old row to empty Notes and repeated migration is a data/schema no-op',real,async()=>database(async pool=>{
 const files=(await readdir('migrations')).filter(f=>/^00[1-5]_[a-z_]+\.sql$/.test(f)).sort();for(const file of files)await pool.query(await readFile(`migrations/${file}`,'utf8'));
 await importCatalog(pool,await syntheticCatalog());await pool.query("INSERT INTO tasting(id,member_google_id,expression_id,rating,note) VALUES('legacy','owner','fixture-expression-a',7,$1)",[JSON.stringify(blankWords())]);
 assert.equal((await pool.query("SELECT count(*)::int AS n FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='tasting' AND column_name='notes'")).rows[0].n,0);
 const sql=await readFile('migrations/006_tasting_notes.sql','utf8');assert.equal(sql.trim(),"ALTER TABLE tasting ADD COLUMN IF NOT EXISTS notes TEXT NOT NULL DEFAULT '' CHECK (length(notes) <= 2000);");await pool.query(sql);
 const loaded=await readTastingContext(pool,'owner','fixture-old-a');assert.ok(loaded.ok);if(loaded.ok)assert.equal(loaded.value.own?.notes,'');
 const before=(await pool.query('SELECT * FROM tasting')).rows;await initialize(pool,'owner@example.test');await initialize(pool,'owner@example.test');assert.deepEqual((await pool.query('SELECT * FROM tasting')).rows,before);
 assert.equal((await pool.query("SELECT count(*)::int AS n FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='tasting' AND column_name='notes'")).rows[0].n,1);await assertUserReferenceRegistry(pool);
}));
test('private Notes round-trip, update, clear, survive sheet draft projection, reject overflow atomically and delete',real,async()=>database(async pool=>{
 await initialize(pool,'owner@example.test,reader@example.test');await importCatalog(pool,await syntheticCatalog());const store=new PostgresStore(pool);
 for(const id of ['owner','reader'])await store.saveMember({googleId:id,email:`${id}@example.test`,displayName:`Synthetic ${id}`});
 const privateNotes='  PRIVATE_NOTES_SENTINEL\nkept as typed.\t';const saved=await saveTasting(pool,'owner',{...input(),notes:privateNotes});assert.ok(saved.ok);if(!saved.ok)return;
 const first=await readTastingContext(pool,'owner','fixture-old-a');assert.ok(first.ok);if(!first.ok)return;assert.equal(first.value.own?.notes,privateNotes);assert.equal((await pool.query('SELECT note FROM tasting')).rows[0].note,JSON.stringify(input().words));
 const projected=draftFromContext(first.value);assert.equal(projected.notes,privateNotes);const resaved=await saveTasting(pool,'owner',{...projected,rating:9});assert.ok(resaved.ok);if(resaved.ok)assert.equal(resaved.value.notes,privateNotes);
 const shelf=await readShelf(pool,'owner','diary');assert.ok(shelf.ok);if(shelf.ok)assert.equal(shelf.value.rows[0].own?.notes,privateNotes);
 const stranger=await readTastingContext(pool,'reader','fixture-expression-a');assert.ok(stranger.ok);if(stranger.ok)assert.equal(stranger.value.own,null);
 const friends=await readFriends(pool,'reader','fixture-expression-a');assert.ok(friends.ok);if(friends.ok){assert.equal(friends.value.total,1);assert.equal(Object.hasOwn(friends.value,'notes'),false);for(const row of friends.value.rows)assert.equal(Object.hasOwn(row,'notes'),false);assert.doesNotMatch(JSON.stringify(friends.value),/PRIVATE_NOTES_SENTINEL/);}
 for(const result of [await readNotebookIdentity(pool,'owner'),await readComparison(pool,'owner',first.value.concepts),await readPersonal(pool,'owner')]){assert.ok(result.ok);assert.ok(!JSON.stringify(result).includes('PRIVATE_NOTES_SENTINEL'));}
 for(const notes of ['Changed Notes','', 'x'.repeat(2000),'🧪'.repeat(2000)]){const r=await saveTasting(pool,'owner',{...input(),notes});assert.ok(r.ok);if(r.ok){assert.equal(r.value.id,saved.value.id);assert.equal(r.value.notes,notes);}const read=await readTastingContext(pool,'owner','fixture-expression-a');assert.ok(read.ok);if(read.ok)assert.equal(read.value.own?.notes,notes);}
 const before=(await pool.query('SELECT * FROM tasting')).rows;assert.deepEqual(await saveTasting(pool,'owner',{...input(),notes:'x'.repeat(2001)}),{ok:false,error:'NOTE_TOO_LONG'});assert.deepEqual((await pool.query('SELECT * FROM tasting')).rows,before);
 await assert.rejects(pool.query('UPDATE tasting SET notes=$1',['x'.repeat(2001)]));assert.deepEqual((await pool.query('SELECT * FROM tasting')).rows,before);await assertUserReferenceRegistry(pool);
 await deleteTasting(pool,'owner','fixture-old-a');assert.equal((await pool.query('SELECT count(*)::int AS n FROM tasting WHERE id=$1',[saved.value.id])).rows[0].n,0);assert.equal((await pool.query('SELECT count(*)::int AS n FROM tasting_pick WHERE tasting_id=$1',[saved.value.id])).rows[0].n,0);
}));
