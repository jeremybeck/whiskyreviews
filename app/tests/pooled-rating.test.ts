import {test} from "node:test";
import assert from "node:assert/strict";
import {poolRatings,ratingText} from "../src/lib/pooled-rating.ts";
const row=(mean:number,n=1,scale_min=0,scale_max=100)=>({mean,n,scale_min,scale_max});
test('known-scale rating is pooled unrounded and shown half up on /5',()=>{
 assert.deepEqual(poolRatings([]),null);assert.deepEqual(poolRatings([row(0)]),{value:0,n:1});
 const result=poolRatings([row(88.46,28)])!;assert.equal(result.value,4.423);assert.equal(result.n,28);assert.equal(ratingText(result.value),'4.4');
 assert.equal(ratingText(poolRatings([row(5,1,0,10)])!.value),'2.5');
 assert.equal(ratingText(poolRatings([row(3,1,1,5)])!.value),'2.5');
});
test('pooled mean weights accepted rating counts, not scales or tasting counts',()=>{
 const rows=[row(88.46,2868),row(8,1,0,10)];const actual=poolRatings(rows)!;
 assert.equal(actual.n,2869);assert.ok(Math.abs(actual.value-(2868*4.423+4)/2869)<1e-14);
 assert.deepEqual(poolRatings([...rows].reverse()),actual);
 assert.deepEqual(poolRatings([row(100,1),row(0,3,0,10)]),{value:1.25,n:4});
});
test('display half-up handles decimal ties without toFixed quirks',()=>{
 for(const [value,text] of [[4.05,'4.1'],[4.15,'4.2'],[4.25,'4.3'],[4.35,'4.4'],[4.45,'4.5'],[4.55,'4.6'],[0,'0.0'],[5,'5.0']] as const)assert.equal(ratingText(value),text);
 assert.equal(ratingText(poolRatings([row(89)])!.value),'4.5');
 assert.equal(ratingText(poolRatings([row(84,1),row(86,3)])!.value),'4.3');
});
test('invalid or unknown aggregates fail instead of inventing a rating',()=>{
 for(const bad of [row(1,0),row(1,-1),row(1,.5),row(1,1,10,0),row(1,1,1,1),row(NaN),row(Infinity),row(-1),row(101),row(1,1,NaN,100)])assert.throws(()=>poolRatings([bad]),/Invalid accepted/);
 assert.throws(()=>poolRatings([row(1,Number.MAX_SAFE_INTEGER),row(1)]));
});

test('one fingerprint uses names for large prints and colour only for small ones',async()=>{
 const {createElement}=await import('react');const {renderToStaticMarkup}=await import('react-dom/server');
 const {Fingerprint}=await import('../src/components/flavour-profile.tsx');const {guideSample}=await import('../src/lib/fingerprint-guide.ts');
 const small=renderToStaticMarkup(createElement(Fingerprint,{data:guideSample,size:48,showDetails:false}));
 assert.ok(!small.includes('print-label'));assert.ok(small.includes('width="48"'));assert.equal((small.match(/data-cell-family=/g)??[]).length,24);
 const large=renderToStaticMarkup(createElement(Fingerprint,{data:guideSample,size:216,showDetails:false}));
 assert.equal((large.match(/print-display-label/g)??[]).length,8);assert.ok(!large.includes('print-caption'));assert.equal((large.match(/data-cell-family=/g)??[]).length,24);
});
