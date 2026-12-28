import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { Pool } from "pg";
import { calledOutFamilies, rankedFamilies, familyGroups, familyOtherNotes } from "../src/lib/flavour-evidence.ts";
import { FAMILIES, readWhisky, expressionByName, PHASES } from "../src/lib/whisky-data.ts";
// Opt-in only: a numeric-only profile reference exported read-only by the operator.
// Private bundle/review text stays outside Git, fixtures and proof. This test prints no review docs.
test("locally imported page data matches both published expression profiles and original-scale summaries", {skip:!process.env.PAGE_REFERENCE_PROFILES || !process.env.TEST_DATABASE_URL}, async()=>{
 const expected=JSON.parse(await readFile(process.env.PAGE_REFERENCE_PROFILES!,"utf8")) as {name:string;review_count:number;phase_review_counts:Record<string,number>;concept_counts:{phase:string;concept_id:string;review_count:number}[];ratings:unknown[]}[];
 const pool=new Pool({connectionString:process.env.TEST_DATABASE_URL,query_timeout:2500,connectionTimeoutMillis:1500});
 try{
  assert.deepEqual(expected.map(r=>r.name),["Lagavulin 16","Ardbeg 10"]);
  for(const reference of expected){
   const id=await expressionByName(pool,reference.name);assert.ok(id,`${reference.name}: unique name resolution`);
   const result=await readWhisky(pool,id);assert.equal(result.state,"ready",reference.name);if(result.state!=="ready")throw new Error("Page data unavailable");
   const data=result.whisky;assert.equal(data.tastingCount,reference.review_count);
   for(const phase of PHASES){assert.equal(data.phases[phase].total,reference.phase_review_counts[phase]??0);const rows=Object.fromEntries(reference.concept_counts.filter(r=>r.phase===phase).map(r=>[r.concept_id,r.review_count]));assert.deepEqual(Object.fromEntries(data.phases[phase].notes.map(r=>[r.id,r.count])),rows);}
   let familySpecificOtherPairs=0;
   for(const phase of PHASES){
    const p=data.phases[phase];const sorted=[...FAMILIES].sort((a,b)=>p.families[b]-p.families[a] || FAMILIES.indexOf(a)-FAMILIES.indexOf(b));
    assert.deepEqual(rankedFamilies(p),sorted);assert.deepEqual(calledOutFamilies(p),sorted.filter(f=>p.total>0 && p.families[f]/p.total>=.25).slice(0,3));
    for(const f of FAMILIES){const groups=familyGroups(p,f);for(const group of groups){assert.equal(group.count,p.notes.find(n=>n.id===group.id)!.count);for(const tag of group.tags)assert.equal(tag.count,p.notes.find(n=>n.id===tag.id)!.count);}
      const other=familyOtherNotes(p,f);familySpecificOtherPairs+=other.length;
      const shown=[...(p.families[f]>0 ? [f] : []),...groups.map(g=>g.id),...groups.flatMap(g=>g.tags.map(t=>t.id)),...other.map(n=>n.id)];
      assert.deepEqual(shown.sort(),p.notes.filter(n=>n.family===f && n.count>0).map(n=>n.id).sort());
      for(const note of other)assert.equal(note.count,p.notes.find(n=>n.id===note.id)!.count);
      assert.deepEqual(groups.flatMap(g=>g.tags.map(t=>t.id)).sort(),p.notes.filter(n=>n.family===f&&n.level==="descriptor").map(n=>n.id).sort());}
   }
   assert.ok(familySpecificOtherPairs>0, "real reference exercises family-specific Other");
   assert.deepEqual(data.ratings,reference.ratings);
   assert.ok(data.reviews.length<=10);assert.ok(data.reviews.every(r=>r.doc.quote_excerpt.length<=280));
  }
 }finally{await pool.end();}
});
