import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Pool} from 'pg';
import {FAMILIES,PHASES,type Family,type Phase,type PhaseData} from '../src/lib/whisky-data.ts';
import {buildSimilarityIndex,type SimilarityBottle} from '../src/lib/whisky-similarity.ts';
import {personalRecommendations,personalSource,startingPool,type PersonalInput} from '../src/lib/personal-scorer.ts';
import {validateFirstOpen,personalBasis} from '../src/lib/profile-contract.ts';
import {initialize,PostgresStore} from '../src/lib/store.ts';
import {importCatalog,assertUserReferenceRegistry,USER_REFERENCES} from '../src/lib/catalog-import.ts';
import {syntheticCatalog} from './support/catalog-fixture.ts';
import {readPersonal,writeFirstOpen,isOnboarded} from '../src/lib/profile-store.ts';
import {saveTasting} from '../src/lib/tasting-store.ts';
import {blankWords} from '../src/lib/tasting-contract.ts';
const bottle=(id:string,counts:Partial<Record<Family,number>>,total=20):SimilarityBottle=>{
 const phase=():PhaseData=>({total,families:Object.fromEntries(FAMILIES.map(f=>[f,counts[f]??0])) as Record<Family,number>,notes:[]});
 return {id,name:`Synthetic ${id}`,meta:[],tastingCount:total,phases:{nose:phase(),palate:phase(),finish:phase()}};
};
const seed=bottle('seed',{peaty:20}),same=bottle('same',{peaty:18,woody:4}),side=bottle('side',{peaty:12,woody:18}),thin=bottle('thin',{peaty:9},9);
const base:PersonalInput={tastings:[],picks:['seed'],excluded:[],redirects:new Map(),concepts:FAMILIES.map(f=>({concept_id:f,label:f,family:f,level:'family',parent_id:null}))};
const picks=(f:Family)=>Object.fromEntries(PHASES.map(p=>[p,[f]])) as Record<Phase,string[]>;
const noPicks=():Record<Phase,string[]>=>({nose:[],palate:[],finish:[]});
const history=bottle('history',{peaty:10,woody:5},10);
for(const c of [
 {name:'own picks take precedence over a conflicting bottle',rating:8,picks:picks('fruity'),b:history,expected:{fruity:1,peaty:0,woody:0}},
 {name:'empty phases borrow catalog rates',rating:8,picks:noPicks(),b:history,expected:{fruity:0,peaty:1,woody:.5}},
 {name:'exactly five phase tastings can be borrowed',rating:6,picks:noPicks(),b:bottle('history',{peaty:5},5),expected:{peaty:1}},
 {name:'four phase tastings cannot be borrowed',rating:8,picks:noPicks(),b:bottle('history',{peaty:4},4),expected:{peaty:0}},
 {name:'rating five adds no borrowed profile',rating:5,picks:noPicks(),b:history,expected:{peaty:0,woody:0}},
 {name:'rating six starts borrowing',rating:6,picks:noPicks(),b:history,expected:{peaty:1,woody:.5}},
 {name:'low rated own picks still count',rating:5,picks:picks('fruity'),b:history,expected:{fruity:1,peaty:0,woody:0}},
 {name:'missing catalog bottle adds nothing',rating:8,picks:noPicks(),b:null,expected:{peaty:0,woody:0}},
 {name:'unmapped own picks block borrowing too',rating:8,picks:{nose:['unknown'],palate:['unknown'],finish:['unknown']},b:history,expected:{peaty:0,woody:0}},
])test(`borrowed scorer: ${c.name}`,()=>{
 const index=buildSimilarityIndex(c.b?[c.b]:[]),source=personalSource({...base,picks:[],tastings:[{expressionId:'history',rating:c.rating,picks:c.picks}]},index);
 for(const p of PHASES){assert.equal(source.phases[p].total,1);for(const [f,n] of Object.entries(c.expected))assert.equal(source.phases[p].families[f as Family],n);}
});
test('borrowing is phase-local, canonical, rating weighted, and leaves seed weights/visible print alone',()=>{
 const mixed={expressionId:'old-history',rating:8,picks:{nose:['fruity'],palate:[],finish:['woody']}},input={...base,picks:[],redirects:new Map([['old-history','history']]),tastings:[mixed]};
 const b={...history,phases:{...history.phases,finish:bottle('empty',{},0).phases.finish}},index=buildSimilarityIndex([b,seed,same,side]);
 const source=personalSource(input,index);assert.equal(source.phases.nose.families.fruity,1);assert.equal(source.phases.nose.families.peaty,0);assert.equal(source.phases.palate.families.peaty,1);assert.equal(source.phases.finish.families.woody,1);
 const thinPalate={...b,phases:{...b.phases,palate:bottle('thin-phase',{peaty:4},4).phases.palate}};
 assert.equal(personalSource(input,buildSimilarityIndex([thinPalate])).phases.palate.families.peaty,0);
 const cycle=personalSource({...input,redirects:new Map([['old-history','loop'],['loop','old-history']])},index);assert.equal(cycle.phases.palate.families.peaty,0);
 const weighted=personalSource({...base,picks:[],tastings:[{expressionId:'history',rating:6,picks:noPicks()},{expressionId:'other',rating:3,picks:picks('fruity')}]},index);
 assert.equal(weighted.phases.nose.families.peaty,4/3);assert.equal(weighted.phases.nose.families.fruity,2/3);
 const blended=personalSource({...base,tastings:[{expressionId:'history',rating:6,picks:noPicks()}]},index);assert.equal(blended.phases.nose.total,3);assert.equal(blended.phases.nose.families.peaty,3);assert.equal(blended.phases.nose.families.woody,.5);
 assert.equal(personalRecommendations(input,index).print.counts.palate.peaty,0);
});
test('borrowed recommendations remain deterministic, exclude tasted aliases and use grounded reasons',()=>{
 const index=buildSimilarityIndex([seed,same,side,history]),input={...base,picks:[],redirects:new Map([['old-seed','seed']]),tastings:[{expressionId:'old-seed',rating:8,picks:noPicks()}]};
 const page=personalRecommendations(input,index);assert.equal(page.familiar.find(r=>r.id==='same')?.reason,'Like Synthetic seed: both lead with peaty notes.');assert.equal(page.sideways[0].reason,'Same peaty core as Synthetic seed, with more woody notes.');
 assert.ok(![...page.familiar,...page.sideways].some(r=>r.id==='seed'));assert.doesNotMatch(JSON.stringify([...page.familiar,...page.sideways].map(r=>r.reason)),/you (picked|ticked|mentioned)|iodine/i);
 const noAnchor={...input,tastings:[{expressionId:'unknown',rating:5,picks:picks('peaty')}]};assert.equal(personalRecommendations(noAnchor,index).familiar[0].reason,'Like your tastings: both lead with peaty notes.');
 const mixedAnchors=[bottle('fruity-anchor',{fruity:20,peaty:19}),bottle('woody-anchor',{woody:20,peaty:19}),bottle('floral-anchor',{floral:20,peaty:19})];
 const borrowedFallback=personalRecommendations({...base,picks:[],tastings:mixedAnchors.map(b=>({expressionId:b.id,rating:8,picks:noPicks()}))},buildSimilarityIndex([...mixedAnchors,same,side]));
 assert.equal(borrowedFallback.familiar.find(r=>r.id==='same')?.reason,'Like your tastings: both lead with peaty notes.');assert.equal(borrowedFallback.sideways.find(r=>r.id==='side')?.reason,'Same peaty core as your tastings, with more woody notes.');
 const bottles=[bottle('one',{peaty:2},7),bottle('two',{peaty:3},11),bottle('three',{peaty:5},13)],tastings=bottles.map((b,i)=>({expressionId:b.id,rating:6+i*.5,picks:noPicks()}));
 const forward=personalSource({...base,picks:[],tastings},buildSimilarityIndex(bottles));assert.deepEqual(personalSource({...base,picks:[],tastings:[...tastings].reverse()},buildSimilarityIndex([...bottles].reverse())),forward);
 assert.deepEqual(personalRecommendations(input,buildSimilarityIndex([history,side,same,seed])),page);
});
test('personal scorer reuses eligibility, canonical exclusions, fixed id ties and grounded sideways reasons',()=>{
 const a={...bottle('a',{peaty:18,woody:4}),name:'Synthetic Zulu'},b={...bottle('b',{peaty:18,woody:4}),name:'Synthetic Alpha'},index=buildSimilarityIndex([seed,same,side,thin,a,b]);
 const input={...base,excluded:['alias'],redirects:new Map([['alias','same'],['old-seed','seed']]),picks:['old-seed']};
 const page=personalRecommendations(input,index);assert.deepEqual(page.familiar.map(r=>r.id),['a','b']);assert.deepEqual(page.sideways.map(r=>r.id),['side']);assert.match(page.sideways[0].reason,/Same peaty core as Synthetic seed, with more woody notes/);
 assert.equal(page.familiar[0].reason,'Like Synthetic seed: both lead with peaty notes.');assert.ok(!JSON.stringify(page).includes('iodine'));
 assert.deepEqual(personalRecommendations(input,buildSimilarityIndex([b,side,same,a,seed,thin])),page);
 assert.equal(personalRecommendations({...base,picks:[]},index).familiar.length,0);assert.equal(personalRecommendations(base,buildSimilarityIndex([seed,bottle('personal-source',{peaty:20})])).familiar[0].id,'personal-source');
 assert.equal(personalRecommendations({...base,redirects:new Map([['seed','loop'],['loop','seed']])},index).pickCount,0);
 const noCore=bottle('unrelated',{woody:20});assert.equal(personalRecommendations(base,buildSimilarityIndex([seed,noCore])).sideways.length,0);
 assert.ok(startingPool(buildSimilarityIndex([bottle('five',{peaty:5},5),bottle('four',{peaty:4},4)])).some(b=>b.id==='five'));assert.equal(startingPool(buildSimilarityIndex([bottle('four',{peaty:4},4)])).length,0);
});
test('rating weighted own picks blend with seeds until three rated; none of the owned sources are suggested',()=>{
 const index=buildSimilarityIndex([seed,same,side]),one={expressionId:'own',rating:9,picks:picks('fruity')};
 const first=personalSource({...base,tastings:[one]},index);assert.equal(first.phases.nose.total,3);assert.equal(first.phases.nose.families.fruity,1);assert.equal(first.phases.nose.families.peaty,2);
 const second=personalSource({...base,tastings:[one,{...one,expressionId:'two',rating:3,picks:picks('woody')}]},index);assert.equal(second.phases.nose.families.fruity,1.5);assert.equal(second.phases.nose.families.woody,.5);assert.equal(second.phases.nose.families.peaty,1);
 const third=personalSource({...base,tastings:[one,one,one]},index);assert.equal(third.phases.nose.families.peaty,0);assert.equal(third.phases.nose.families.fruity,3);
 assert.equal(personalRecommendations({...base,tastings:[{...one,expressionId:'same'}],excluded:['side']},index).familiar.length,0);
});
test('sideways anchors must also have less of the candidate leading family; zero counts stay out of copy',()=>{
 const rich={...seed,phases:bottle('seed',{peaty:20,woody:19}).phases};
 const own=Array.from({length:3},(_,i)=>({expressionId:`own-${i}`,rating:8,picks:picks('peaty')}));
 const page=personalRecommendations({...base,tastings:own},buildSimilarityIndex([rich,side]));
 assert.equal(page.sideways[0].reason,'Same peaty core as your tastings, with more woody notes.');
 for(const [n,p,text] of [[1,0,'1 tasting'],[2,0,'2 tastings'],[0,1,'1 pick'],[0,2,'2 picks'],[1,2,'2 picks and 1 tasting']] as const){assert.ok(personalBasis(n,p).includes(`Based on your ${text} so far`));assert.ok(!personalBasis(n,p).includes('0 picks'));}
});
test('First open validates exact DTO, shared name rules, Skip and pick cap',()=>{
 assert.equal(validateFirstOpen({skip:false,picks:['one'],displayName:' Alex '}).ok,true);assert.equal(validateFirstOpen({skip:true,picks:[]}).ok,true);
 for(const x of [null,[],{skip:true,picks:['one']},{skip:false,picks:[],displayName:'Alex'},{skip:false,picks:['one','one'],displayName:'Alex'},{skip:false,picks:['a','b','c','d'],displayName:'Alex'},{skip:false,picks:['one'],displayName:'a@example.test'},{skip:false,picks:['one'],displayName:'Alex',member:'other'}])assert.equal(validateFirstOpen(x).ok,false);
});
test('005 is additive/idempotent, onboarding atomic, redirects and guard fail closed; personal data stays private',{skip:!process.env.TEST_DATABASE_URL},async()=>{
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL}),schema=`profile_test_${process.pid}`;await admin.query(`CREATE SCHEMA ${schema}`);const pool=new Pool({connectionString:process.env.TEST_DATABASE_URL,options:`-c search_path=${schema}`});
 try{await initialize(pool,'');await importCatalog(pool,await syntheticCatalog());const store=new PostgresStore(pool);
  await store.saveMember({googleId:'a',email:'a@example.test',displayName:'Alex'});await store.saveMember({googleId:'b',email:'b@example.test',displayName:'Morgan'});assert.equal(await isOnboarded(pool,'a'),false);
  assert.ok((await writeFirstOpen(pool,'a',{skip:false,picks:['fixture-old-a'],displayName:'Alex Notebook'})).ok);assert.equal(await isOnboarded(pool,'a'),true);assert.equal(await isOnboarded(pool,'b'),false);assert.equal((await store.member('a'))?.displayName,'Alex Notebook');
  const before=(await pool.query('SELECT * FROM member_pick')).rows;assert.ok((await writeFirstOpen(pool,'a',{skip:true,picks:[]})).ok);assert.deepEqual((await pool.query('SELECT * FROM member_pick')).rows,before);await initialize(pool,'');assert.deepEqual((await pool.query('SELECT * FROM member_pick')).rows,before);assert.equal(await isOnboarded(pool,'a'),true);
  await assertUserReferenceRegistry(pool);await assert.rejects(assertUserReferenceRegistry(pool,USER_REFERENCES.filter(x=>x.table!=='member_pick')),/REGISTRY_INCOMPLETE/);
  assert.equal((await writeFirstOpen(pool,'a',{skip:false,picks:['fixture-expression-a','fixture-old-a'],displayName:'Should rollback'})).ok,false);assert.equal((await store.member('a'))?.displayName,'Alex Notebook');assert.deepEqual((await pool.query('SELECT * FROM member_pick')).rows,before);
  const payload={expressionId:'fixture-expression-a',releaseId:null,rating:8,picks:picks('peaty'),notes:'',words:blankWords(),ontologyVersion:'whiskey-tasting-v1'};assert.ok((await saveTasting(pool,'a',payload)).ok);
  const a=await readPersonal(pool,'a'),b=await readPersonal(pool,'b');assert.ok(a.ok&&b.ok);if(a.ok&&b.ok){assert.deepEqual(a.value.picks,['fixture-expression-a']);assert.deepEqual(b.value.picks,[]);assert.equal(a.value.page.tastingCount,1);assert.equal(b.value.page.tastingCount,0);assert.equal(b.value.page.familiar.length,0);}
  assert.ok((await writeFirstOpen(pool,'b',{skip:true,picks:[]})).ok);assert.equal(await isOnboarded(pool,'b'),true);assert.equal((await store.member('b'))?.displayName,'Morgan');
  await pool.query("CREATE FUNCTION refuse_pick() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Synthetic failure'; END $$");await pool.query('CREATE TRIGGER refuse_pick BEFORE INSERT ON member_pick FOR EACH ROW EXECUTE FUNCTION refuse_pick()');
  await store.saveMember({googleId:'c',email:'c@example.test',displayName:'Casey'});assert.equal((await writeFirstOpen(pool,'c',{skip:false,picks:['fixture-expression-a'],displayName:'Rollback name'})).ok,false);assert.equal((await store.member('c'))?.displayName,'Casey');assert.equal(await isOnboarded(pool,'c'),false);
 }finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
});
