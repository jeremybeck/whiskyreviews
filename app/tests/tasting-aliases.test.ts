import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile,mkdtemp,writeFile,rm} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {spawnSync} from 'node:child_process';
import {parseAliasCsv,buildLexicon,normalise,type LexiconConcept} from '../src/lib/tasting-lexicon.ts';
import {aliasReview} from '../scripts/tasting-alias-review.ts';
import {aliasFixture,concepts} from './support/tasting-match-cases.ts';
const csvPath=resolve('src/lib/tasting-aliases.csv'),ontologyPath=resolve('../data/app_bundle/v1/ontology.json');
const csv=()=>readFile(csvPath,'utf8');
test('curated CSV has127 validated rows and records the two Director-approved repairs',async()=>{
 const rows=parseAliasCsv(await csv());assert.equal(rows.length,127);assert.equal(rows.filter(r=>r.kind==='direct').length,116);assert.equal(rows.filter(r=>r.kind==='ask').length,11);assert.equal(rows.some(r=>r.term==='winey'),false);
 assert.deepEqual(rows.find(r=>r.term==='grassy')?.conceptIds,['floral.herbal','floral.leafy_green','floral.leafy_green.cut_grass']);
 const lexicon=buildLexicon(aliasFixture,rows);for(const r of rows){assert.equal(normalise(r.term),r.term);assert.ok(lexicon.entries.find(e=>e.term===r.term));}
});
for(const [value,error] of [
 ['term,concept_ids,kind\nPear,apple,direct','line 2'],['term,concept_ids,kind\npear,apple,direct\npear,berry,direct','duplicate'],
 ['term,concept_ids,kind\npear,apple berry,direct','wrong number'],['term,concept_ids,kind\npear,apple,ask','wrong number'],
 ['term,concept_ids,kind\npear,apple apple,ask','distinct'],['term,concept_ids,kind\npear,apple,wrong','kind'],
 ['"term,concept_ids,kind"','header'],['term,concept_ids,kind\n"pear,apple,direct','unclosed'],['term,concept_ids,kind\n"pear"x,apple,direct','closing quote'],
 ['term,concept_ids,kind\npear,apple','three columns'],['term,concept_ids,kind\n,apple,direct','normalised'],
])test(`CSV rejects malformed data: ${error}`,()=>assert.throws(()=>parseAliasCsv(value),new RegExp(error)));
test('ontology labels/aliases/source_terms union ambiguity; direct redundancies/conflicts and unknown/other ids fail',()=>{
 const row=(term:string,ids:string,kind='direct')=>parseAliasCsv(`term,concept_ids,kind\n${term},${ids},${kind}`);
 assert.throws(()=>buildLexicon(concepts,row('apple','apple')),/redundant.*apple/);assert.throws(()=>buildLexicon(concepts,row('apple','berry')),/conflicting.*apple.*berry/);
 assert.throws(()=>buildLexicon(concepts,row('new','missing')),/unknown.*missing/);assert.throws(()=>buildLexicon(concepts,row('new','unknown')),/other concept/);
 const cs=[...concepts,{concept_id:'new',label:'Unique',level:'descriptor',family:'fruity',aliases:['apple'],source_terms:{synthetic:['Shared']}}];
 const lexicon=buildLexicon(cs,[]);assert.equal(lexicon.entries.find(e=>e.term==='apple')?.kind,'ask');assert.deepEqual(lexicon.entries.find(e=>e.term==='apple')?.conceptIds,['apple','new']);assert.equal(lexicon.entries.find(e=>e.term==='shared')?.kind,'direct');
 const emptyAliases=buildLexicon(concepts.map(({aliases,source_terms,...rest})=>rest),[]);assert.equal(emptyAliases.entries.some(e=>e.term==='fume'),false);assert.equal(emptyAliases.entries.some(e=>e.term==='other smoke'),false);assert.equal(emptyAliases.entries.find(e=>e.term==='fruity')?.conceptIds[0],'fruity');
});
test('review generator groups every row once; CLI stdout and injected output path agree',async()=>{
 const rows=parseAliasCsv(await csv()),table=aliasReview(rows,aliasFixture);assert.match(table,/Total rows: 127 \(direct 116, ask 11\)/);assert.match(table,/## Floral/);assert.equal(table.split('\n').filter(s=>s.startsWith('| ')&&!s.startsWith('| Word')).length,127);
 const dir=await mkdtemp(join(tmpdir(),'tasting-alias-review-'));
 try{
  const ontology=join(dir,'ontology.json'),output=join(dir,'review.md');await writeFile(ontology,JSON.stringify({concepts:aliasFixture}));
  const run=(args:string[])=>spawnSync(process.execPath,['scripts/tasting-alias-review.ts',...args,'--ontology',ontology,'--aliases',csvPath],{encoding:'utf8'});
  const printed=run([]);assert.equal(printed.status,0,printed.stderr);assert.equal(printed.stdout,table);const written=run([output]);assert.equal(written.status,0,written.stderr);assert.equal(written.stdout,'');assert.equal(await readFile(output,'utf8'),table);
 }finally{await rm(dir,{recursive:true,force:true});}
});
test('real ontology: all CSV ids/terms are valid and all19 native ambiguities ask',{skip:!existsSync(ontologyPath)?'Local gitignored ontology is absent; synthetic validation still runs':false},async()=>{
 const data=JSON.parse(await readFile(ontologyPath,'utf8')) as {concepts:LexiconConcept[]},rows=parseAliasCsv(await csv()),native=buildLexicon(data.concepts,[]),lexicon=buildLexicon(data.concepts,rows);
 const ambiguous=native.entries.filter(e=>e.conceptIds.length>1);assert.equal(ambiguous.length,19);for(const e of ambiguous)assert.equal(lexicon.entries.find(r=>r.term===e.term)?.kind,'ask');for(const e of lexicon.entries)assert.ok(e.term.length>0);
 const table=aliasReview(rows,data.concepts);assert.equal(table.split('\n').filter(s=>s.startsWith('| ')&&!s.startsWith('| Word')).length,127);
 if(process.env.ALIAS_REVIEW_OUTPUT)await writeFile(process.env.ALIAS_REVIEW_OUTPUT,table);
});

test('review introduction explains family chips',()=>{assert.ok(aliasReview([],concepts).includes('A family word such as "peaty", "fruity" or "woody" selects the family chip itself (for example Peaty), not a single flavour under it.'));});
