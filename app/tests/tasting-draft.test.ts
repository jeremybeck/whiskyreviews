import {test} from 'node:test';
import assert from 'node:assert/strict';
import {encodeTastingDraft,restoreTastingDraft,clearTastingDrafts} from '../src/lib/tasting-draft.ts';
import {blankPicks,blankWords,type TastingInput,type TastingContext} from '../src/lib/tasting-contract.ts';
const input:TastingInput={expressionId:'synthetic-expression',releaseId:null,rating:8.5,picks:blankPicks(),notes:'',words:blankWords(),ontologyVersion:'synthetic-v1'};
const context:TastingContext={expressionId:input.expressionId,name:'Synthetic bottle',memberKey:'synthetic-member',ontologyVersion:'synthetic-v2',concepts:[],releases:[],own:{...input,id:'synthetic-tasting',createdAt:new Date(1000).toISOString(),updatedAt:new Date(3000).toISOString()}};
test('device draft prefers a newer server copy and retains the recorded timestamp on restore',()=>{
 assert.equal(restoreTastingDraft(encodeTastingDraft(input,'edit',2000),context),null);
 const raw=encodeTastingDraft(input,'edit',4000);assert.deepEqual(restoreTastingDraft(raw,context),{...input,ontologyVersion:'synthetic-v2'});assert.equal(JSON.parse(raw).recordedAt,4000);
});
test('device draft restores only actual edit or failed-save records; rejects legacy no-op and malformed values',()=>{
 for(const raw of [JSON.stringify(input),'not-json',JSON.stringify({version:2,reason:'open',recordedAt:4000,input}),JSON.stringify({version:2,reason:'edit',input}),encodeTastingDraft({...input,rating:12},'edit',4000),encodeTastingDraft({...input,expressionId:'another'},'edit',4000)])assert.equal(restoreTastingDraft(raw,context),null);
 assert.deepEqual(restoreTastingDraft(encodeTastingDraft(input,'failed-save',4000),context),{...input,ontologyVersion:'synthetic-v2'});
 const blank={...input,rating:0};assert.equal(restoreTastingDraft(encodeTastingDraft(blank,'edit',4000),{...context,own:null})?.rating,0);
});
test('sign-out clears only tasting drafts, preserving unrelated device settings',()=>{
 const map=new Map([['drammerly:tasting:v1:member:bottle','draft'],['drammerly:tasting:v1:other:bottle','other draft'],['theme','dark']]);
 const storage={get length(){return map.size;},key:(i:number)=>[...map.keys()][i]??null,removeItem:(key:string)=>{map.delete(key);}};
 clearTastingDrafts(storage);assert.deepEqual([...map],[['theme','dark']]);
});
