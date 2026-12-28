import { test } from "node:test";
import assert from "node:assert/strict";
import { FAMILIES, type PhaseData } from "../src/lib/whisky-data.ts";
import { calledOutFamilies, rankedFamilies, familyGroups, familyOtherNotes } from "../src/lib/flavour-evidence.ts";
function phase(total:number,counts:number[]):PhaseData {return {total,families:Object.fromEntries(FAMILIES.map((f,i)=>[f,counts[i]??0])) as PhaseData["families"],notes:[]};}
test("option A calls out at most three families per phase at or above one quarter",()=>{
 assert.deepEqual(calledOutFamilies(phase(100,[25,24,80,2,30,0,26,0])),["peaty","woody","spicy"]);
 assert.deepEqual(calledOutFamilies(phase(100,[25,24,0,0,0,0,0,0])),["fruity"]);
 assert.deepEqual(calledOutFamilies(phase(3,[1,0,2,0,0,0,0,0])),["peaty","fruity"]);
 assert.deepEqual(calledOutFamilies(phase(0,[0,0,0,0,0,0,0,0])),[]);
});
test("equal family counts keep fixed wheel order; zeros rank last and never call out",()=>{
 const p=phase(4,[1,1,1,1,0,0,0,0]);assert.deepEqual(rankedFamilies(p),[...FAMILIES]);assert.deepEqual(calledOutFamilies(p),["fruity","floral","peaty"]);
 assert.deepEqual(calledOutFamilies(phase(4,[])),[]);
});
test("groups and tags retain stored counts and parentage without summing or changing evidence",()=>{
 const p=phase(3,[0,0,2]);p.notes=[{id:"peaty.smoke",label:"Smoke group",level:"subfamily",family:"peaty",parent:"peaty",count:2,directCount:0},{id:"peaty.smoke.ash",label:"Ash",level:"descriptor",family:"peaty",parent:"peaty.smoke",count:1,directCount:1}];
 const before=JSON.stringify(p),groups=familyGroups(p,"peaty");assert.equal(groups[0].count,2);assert.equal(groups[0].tags[0].count,1);assert.equal(JSON.stringify(p),before);
});

test("family-specific Other is preserved separately with stored label/count and no invented group",()=>{
 const p=phase(4,[0,0,2]);p.notes=[{id:"other.peaty",label:"Other peaty",level:"other",family:"peaty",parent:"peaty",count:1,directCount:1},{id:"other.unknown",label:"Unknown",level:"other",family:null,parent:null,count:1,directCount:1}];
 const before=JSON.stringify(p);assert.deepEqual(familyGroups(p,"peaty"),[]);assert.deepEqual(familyOtherNotes(p,"peaty"),[p.notes[0]]);assert.equal(JSON.stringify(p),before);
});
