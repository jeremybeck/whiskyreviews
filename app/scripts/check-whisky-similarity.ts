// Read only. Outputs aggregate bottle fingerprints/ranks, never reviews or personal data.
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
import {PHASES,FAMILIES,type Fingerprint,type ExpressionRow} from '../src/lib/whisky-data.ts';
import {buildSimilarityIndex,similarWhiskies,type SimilarityBottle} from '../src/lib/whisky-similarity.ts';
const path=resolve(process.argv[2]??'../data/app_bundle/v1/bundle.json');
const bundle=JSON.parse(await readFile(path,'utf8'));
const fingerprints=new Map<string,Fingerprint[]>();
for(const fp of bundle.fingerprints){const rows=fingerprints.get(fp.expression_id)??[];rows.push(fp);fingerprints.set(fp.expression_id,rows);}
const bottles:SimilarityBottle[]=bundle.expressions.map((e:ExpressionRow['card'] & {expression_id:string;display_name:string})=>({
 id:e.expression_id,name:e.display_name,meta:[],tastingCount:0,
 phases:Object.fromEntries(PHASES.map(p=>{const fp=fingerprints.get(e.expression_id)?.find(f=>f.phase===p);return [p,{total:fp?.phase_review_count??0,notes:[],families:Object.fromEntries(FAMILIES.map(f=>[f,fp?.concept_counts.find(c=>c.concept_id===f)?.count??0]))}];})),
}));
const redirects=new Map<string,string>(bundle.redirects.map((r:{source_id:string;target_id:string})=>[r.source_id,r.target_id]));
const index=buildSimilarityIndex(bottles,redirects);
console.log(JSON.stringify({bottles:index.bottles.length,eligible:index.bottles.filter(b=>PHASES.every(p=>b.phases[p].total>=10)).length}));
for(const name of ['Lagavulin 16','Ardbeg 10','Glenfiddich 12']){
 const source=bottles.find(b=>b.name===name);assert.ok(source,`Source missing: ${name}`);
 const results=similarWhiskies(source,index,redirects);
 assert.equal(results.length,5);assert.ok(results.every(b=>b.id!==source.id && PHASES.every(p=>b.phases[p].total>=10)));
 console.log(JSON.stringify({source:name,results:results.map((b,i)=>({rank:i+1,name:b.name,similarity:Number(b.similarity.toFixed(6)),phaseCounts:PHASES.map(p=>b.phases[p].total)}))}));
}
