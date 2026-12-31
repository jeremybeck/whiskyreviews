import {test} from 'node:test';
import assert from 'node:assert/strict';
import {emptyPrint,memberPrint,printChanges,printData,meanMentionPercent} from '../src/lib/member-print.ts';
import {FAMILIES,PHASES,type Concept} from '../src/lib/whisky-data.ts';
const concepts:Concept[]=FAMILIES.flatMap(f=>[{concept_id:f,label:f,family:f,parent_id:null,level:'family'},...Array.from({length:6},(_,i)=>({concept_id:`${f}.synthetic${i}`,label:'Synthetic',family:f,parent_id:f,level:'descriptor'}))]);
concepts.push({concept_id:'unknown',label:'Not sure',family:null,parent_id:null,level:'other'});
const picks=(nose:string[]=[],palate:string[]=[],finish:string[]=[])=>({picks:{nose,palate,finish}});
test('empty and first print: all phases count tastings, family is deduplicated and unknown has no family',()=>{
 assert.deepEqual(memberPrint([],concepts),emptyPrint());
 const after=memberPrint([picks(['fruity','fruity.synthetic0','unknown'],[],['peaty'])],concepts);
 assert.equal(after.total,1);assert.equal(after.counts.nose.fruity,1);assert.equal(after.counts.finish.peaty,1);assert.equal(meanMentionPercent(after,'fruity'),33);
 assert.deepEqual(printChanges({before:emptyPrint(),after}),[]);
 const view=printData(after);for(const p of PHASES){assert.equal(view.phases[p].total,1);assert.deepEqual(view.phases[p].families,after.counts[p]);}
});
test('add and edit remove old picks rather than accumulating; ratings do not weight mention rates',()=>{
 const a=picks(['fruity'],['fruity'],['peaty']),b=picks(['woody'],[],[]);
 const before=memberPrint([a],concepts),after=memberPrint([a,b],concepts);
 assert.equal(after.total,2);assert.equal(meanMentionPercent(after,'fruity'),33);assert.equal(meanMentionPercent(after,'peaty'),17);
 const edit=memberPrint([picks([],[],['spicy']),b],concepts);assert.equal(edit.total,2);assert.equal(edit.counts.nose.fruity,0);assert.equal(edit.counts.finish.peaty,0);assert.equal(edit.counts.finish.spicy,1);
 assert.ok(printChanges({before:after,after:edit}).some(r=>r.family==='fruity'&&r.change===-33));
});
test('many picks and tasting ordering are deterministic; fixed family order breaks equal absolute deltas',()=>{
 const rows=Array.from({length:1000},()=>picks(concepts.filter(c=>c.family==='fruity').map(c=>c.concept_id),['woody'],['spicy']));
 const print=memberPrint(rows,concepts);assert.equal(print.counts.nose.fruity,1000);assert.equal(print.counts.nose.woody,0);assert.equal(print.total,1000);
 assert.deepEqual(memberPrint([...rows].reverse(),[...concepts].reverse()),print);
 const before=memberPrint([picks()],concepts),after=memberPrint([picks([...FAMILIES])],concepts);
 assert.deepEqual(printChanges({before,after}).map(r=>r.family),['fruity','floral','peaty']);
});
test('approved round2 endpoints, list deltas and print rates use the same counts; steady suppresses sub-point motion',()=>{
 const after=emptyPrint();after.total=12;
 const rows=[[9,2,6,2,7,2,3,2],[9,2,6,2,5,2,5,3],[9,1,2,3,7,1,7,3]];
 for(const [i,p] of PHASES.entries())for(const [j,f] of FAMILIES.entries())after.counts[p][f]=rows[i][j];
 const before=structuredClone(after);before.total=11;before.counts.nose.peaty--;before.counts.palate.cereal--;before.counts.finish.sulphury--;
 assert.deepEqual(printChanges({before,after}).map(({family,before,after,change})=>({family,before,after,change})),[{family:'fruity',before:82,after:75,change:-7},{family:'woody',before:58,after:53,change:-5},{family:'spicy',before:45,after:42,change:-3}]);
 for(const row of printChanges({before,after})){const view=printData(after);assert.equal(row.after,Math.round(PHASES.reduce((sum,p)=>sum+view.phases[p].families[row.family]/view.phases[p].total,0)/3*100));assert.equal(row.change,row.after-row.before);}
 const steady=emptyPrint();steady.total=40;for(const p of PHASES)for(const f of FAMILIES)steady.counts[p][f]=20;
 const later=structuredClone(steady);later.total=41;for(const p of PHASES)for(const f of FAMILIES)later.counts[p][f]++;
 // Rounded endpoints, not a separately rounded raw delta, determine displayed motion.
 assert.equal(printChanges({before:steady,after:later})[0].change,1);
 const steadyBefore=emptyPrint();steadyBefore.total=40;const base=[30,4,16,8,20,4,12,4];
 for(const p of PHASES)for(const [i,f] of FAMILIES.entries())steadyBefore.counts[p][f]=base[i];
 const steadyAfter=structuredClone(steadyBefore);steadyAfter.total=41;
 for(const [pi,p] of PHASES.entries())for(const [i,f] of FAMILIES.entries())steadyAfter.counts[p][f]=[[31,4,17,8,21,4,12,4],[31,4,16,8,21,4,13,4],[30,4,16,9,20,4,12,4]][pi][i];
 assert.deepEqual(printChanges({before:steadyBefore,after:steadyAfter}),[]);
});
