import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Pool} from 'pg';
import {compareFamilies,memberComparison,emptyComparison,COMPARISON_PHASE,type ComparisonCounts} from '../src/lib/bottle-comparison.ts';
import {FAMILIES,type Family,type Concept} from '../src/lib/whisky-data.ts';
import {blankPicks,blankWords} from '../src/lib/tasting-contract.ts';
import {initialize,PostgresStore} from '../src/lib/store.ts';
import {importCatalog} from '../src/lib/catalog-import.ts';
import {syntheticCatalog} from './support/catalog-fixture.ts';
import {saveTasting,deleteTasting} from '../src/lib/tasting-store.ts';
import {readComparison} from '../src/lib/comparison-store.ts';
const concepts:Concept[]=[{concept_id:'peaty',label:'Peaty',family:'peaty',level:'family',parent_id:null},{concept_id:'smoke',label:'Smoke',family:'peaty',level:'descriptor',parent_id:'peaty'},{concept_id:'woody',label:'Woody',family:'woody',level:'family',parent_id:null}];
const side=(total:number,counts:Partial<Record<Family,number>>):ComparisonCounts=>({total,counts:{...emptyComparison().counts,...counts}});
test('selected-phase mentions count each family once per own tasting and exclude undescribed comparison phases',()=>{
 const result=memberComparison([{picks:{...blankPicks(),[COMPARISON_PHASE]:['smoke','peaty','woody']}},{picks:{...blankPicks(),[COMPARISON_PHASE]:['smoke']}},{picks:{...blankPicks(),nose:['woody']}},{picks:blankPicks()}],concepts);
 assert.deepEqual(result,side(2,{peaty:2,woody:1}));
 assert.deepEqual(memberComparison([],concepts),emptyComparison());
});
test('Director phase is explicitly palate; nose picks cannot contribute',()=>{
 assert.equal(COMPARISON_PHASE,'palate');
 assert.deepEqual(memberComparison([{picks:{...blankPicks(),nose:['peaty'],palate:['woody']}},{picks:{...blankPicks(),nose:['peaty']}}],concepts),side(1,{woody:1}));
});
test('comparison verdicts name identical/different leader sets and every tied family in fixed order',()=>{
 assert.equal(compareFamilies(side(5,{peaty:4}),side(10,{peaty:8})).verdict,'You both lean peaty.');
 assert.equal(compareFamilies(side(5,{woody:4}),side(10,{peaty:8})).verdict,'You lean woody; this bottle leans peaty.');
 assert.equal(compareFamilies(side(5,{woody:4,peaty:4}),side(10,{peaty:8})).verdict,'You lean Peaty and Woody; this bottle leans Peaty.');
 assert.equal(compareFamilies(side(5,{woody:4,peaty:4}),side(10,{peaty:8,woody:8})).verdict,'You both lean Peaty and Woody.');
 assert.equal(compareFamilies(side(5,{woody:4,peaty:4,fruity:4}),side(10,{peaty:8})).verdict,'You lean Fruity, Peaty and Woody; this bottle leans Peaty.');
 const all=side(5,Object.fromEntries(FAMILIES.map(f=>[f,5])));assert.equal(compareFamilies(all,all).verdict,'You both lean Fruity, Floral, Peaty, Cereal, Woody, Feinty, Spicy and Sulphury.');
 assert.equal(compareFamilies(emptyComparison(),all).state,'empty');assert.equal(compareFamilies(all,side(5,{})).state,'empty');assert.equal(compareFamilies(all,emptyComparison()).state,'empty');
});
test('early read uses comparison-phase tasting count, singular/plural, and ends at five',()=>{
 for(const n of [1,2,4])assert.equal(compareFamilies(side(n,{peaty:n}),side(9,{peaty:5})).early,`Early read: ${n} ${n===1?'tasting':'tastings'}`);
 assert.equal(compareFamilies(side(5,{peaty:5}),side(9,{peaty:5})).early,null);
});
test('bounded database counts are private, phase-local, unweighted and survive redirects/edit/delete',{skip:!process.env.TEST_DATABASE_URL},async()=>{
 const admin=new Pool({connectionString:process.env.TEST_DATABASE_URL}),schema=`comparison_test_${process.pid}`;await admin.query(`CREATE SCHEMA ${schema}`);
 const pool=new Pool({connectionString:process.env.TEST_DATABASE_URL,options:`-c search_path=${schema}`});
 try{
  await initialize(pool,'one@example.test,two@example.test');const source=await syntheticCatalog();await importCatalog(pool,source);const ontology=JSON.parse(source.ontologyText).concepts as Concept[],store=new PostgresStore(pool);
  for(const id of ['one','two'])await store.saveMember({googleId:id,email:`${id}@example.test`,displayName:'Synthetic Member'});
  const input={expressionId:'fixture-old-a',releaseId:null,rating:1,picks:{...blankPicks(),[COMPARISON_PHASE]:['peaty.smoky_burnt.smoke','peaty']},notes:'',words:{...blankWords(),[COMPARISON_PHASE]:'PRIVATE own text'},ontologyVersion:'whiskey-tasting-v1'};
  assert.ok((await saveTasting(pool,'one',input)).ok);assert.ok((await saveTasting(pool,'two',{...input,rating:10})).ok);
  // An unrelated expression with only nose picks must not change palate totals.
  await pool.query("INSERT INTO tasting(id,member_google_id,expression_id,rating,note) VALUES('palate-only','one','synthetic-other',10,$1),('foreign-nose','two','synthetic-third',10,$1)",[JSON.stringify(blankWords())]);
  await pool.query("INSERT INTO tasting_pick VALUES('palate-only','nose','peaty'),('foreign-nose','palate','peaty')");
  const read=await readComparison(pool,'one',ontology);assert.ok(read.ok);if(!read.ok)return;assert.deepEqual(read.value,side(1,{peaty:1}));assert.doesNotMatch(JSON.stringify(read),/PRIVATE|email|google|rating|words/i);
  assert.ok((await saveTasting(pool,'one',{...input,expressionId:'fixture-expression-a',rating:10,picks:{...blankPicks(),nose:['peaty']}})).ok);
  const edited=await readComparison(pool,'one',ontology);assert.ok(edited.ok);if(edited.ok)assert.deepEqual(edited.value,emptyComparison());
  await deleteTasting(pool,'one','fixture-old-a');const deleted=await readComparison(pool,'one',ontology);assert.ok(deleted.ok);if(deleted.ok)assert.deepEqual(deleted.value,emptyComparison());
  assert.equal((await readComparison(pool,'missing',ontology)).ok,false);
  await pool.query("DELETE FROM allowlist WHERE email='one@example.test'");assert.equal((await readComparison(pool,'one',ontology)).ok,false);
 }finally{await pool.end();await admin.query(`DROP SCHEMA ${schema} CASCADE`);await admin.end();}
});
