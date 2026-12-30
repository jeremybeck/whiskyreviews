import assert from "node:assert/strict";
import { test } from "node:test";
import { guideReturn, guideSample } from "../src/lib/fingerprint-guide.ts";
import { FAMILIES, PHASES } from "../src/lib/whisky-data.ts";

test("guide keeps a local whisky origin including its page and anchor",()=>{
  const origin="/whisky/synthetic-example?after=synthetic-cursor#tastings";
  assert.equal(guideReturn(origin),origin);
  for(const unsafe of [undefined,[origin],"//elsewhere.invalid","https://elsewhere.invalid/whisky/a","/\\elsewhere.invalid","/sign-in","/whisky/a/../../sign-in","javascript:alert(1)","/whisky/a\n"])assert.equal(guideReturn(unsafe),"/");
});
test("illustrative guide counts are bounded and independent of real reviews",()=>{
  assert.equal(guideSample.name,"a sample whisky");
  assert.deepEqual(guideSample.reviews,[]);assert.deepEqual(guideSample.ratings,[]);
  for(const p of PHASES)for(const f of FAMILIES)assert.ok(guideSample.phases[p].families[f]>=0 && guideSample.phases[p].families[f]<=guideSample.phases[p].total);
});

// Frozen a89a1ec revision-data.ts, transposed to phase-major wheel order.
test("guide sample preserves approved counts and called-out family pattern",async()=>{
  const {calledOutFamilies}=await import("../src/lib/flavour-evidence.ts");
  const expected={nose:[25,4,85,8,35,12,27,3],palate:[40,3,79,12,31,10,35,2],finish:[12,1,73,6,37,15,23,2]};
  const called={nose:["peaty","woody","spicy"],palate:["peaty","fruity","spicy"],finish:["peaty","woody"]};
  for(const phase of PHASES){
    assert.deepEqual(FAMILIES.map(f=>guideSample.phases[phase].families[f]),expected[phase]);
    assert.deepEqual(calledOutFamilies(guideSample.phases[phase]),called[phase]);
  }
});
