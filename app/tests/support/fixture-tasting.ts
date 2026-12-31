import {fixtureRemoveWishlist} from './fixture-shelf.ts';
import {memberPrint} from '../../src/lib/member-print.ts';
import {syntheticCatalog} from './catalog-fixture.ts';
import {fixtureWhisky} from './fixture-whisky.ts';
import {validateTasting,type TastingContext,type TastingResult,type OwnTasting,type SavedTasting} from '../../src/lib/tasting-contract.ts';
const shared=globalThis as typeof globalThis & {__drammerlyFixtureTastings?:Map<string,OwnTasting>};
const records=()=>shared.__drammerlyFixtureTastings??=new Map();
export const fixtureOwnTastings=(member:string)=>[...records()].filter(([k])=>JSON.parse(k)[0]===member).map(([,r])=>r);
const key=(member:string,id:string)=>JSON.stringify([member,id]);
export async function fixtureTastingContext(member:string,id:string):Promise<TastingResult<TastingContext>>{
 const whisky=await fixtureWhisky(id,'');if(whisky.state!=='ready')return {ok:false,error:'EXPRESSION_NOT_FOUND'};
 const source=await syntheticCatalog(),ontology=JSON.parse(source.ontologyText);
 // Real-scale shape with entirely invented labels; never load private review data.
 for(const family of ['fruity','floral','cereal','woody','feinty','spicy','sulphury']){
  ontology.concepts.push({concept_id:`${family}.group`,label:`${family} group`,family,level:'subfamily',parent_id:family});
  for(let i=0;i<8;i++)ontology.concepts.push({concept_id:`${family}.group.note${i}`,label:`Synthetic ${family} ${i}`,family,level:'descriptor',parent_id:`${family}.group`});
  ontology.concepts.push({concept_id:`other.${family}`,label:`Other ${family}`,family,level:'other',parent_id:family});
 }
 return {ok:true,value:{expressionId:whisky.whisky.id,name:whisky.whisky.name,memberKey:member,ontologyVersion:ontology.ontology_version,concepts:ontology.concepts,
  releases:id.startsWith('fixture-catalog-')?[]:[{id:'fixture-release-a',label:'Batch Fixture'}],own:records().get(key(member,whisky.whisky.id))??null}};
}
export async function fixtureSaveTasting(member:string,input:unknown):Promise<TastingResult<SavedTasting>>{
 const parsed=validateTasting(input);if(!parsed.ok)return parsed;const context=await fixtureTastingContext(member,parsed.value.expressionId);if(!context.ok)return context;
 const c=context.value;if(c.ontologyVersion!==parsed.value.ontologyVersion)return {ok:false,error:'CATALOG_CHANGED'};
 if(Object.values(parsed.value.picks).flat().some(id=>!c.concepts.some(x=>x.concept_id===id)))return {ok:false,error:'UNKNOWN_CONCEPT'};
 if(parsed.value.releaseId&&!c.releases.some(x=>x.id===parsed.value.releaseId))return {ok:false,error:'RELEASE_MISMATCH'};
 const own=()=>[...records()].filter(([k])=>JSON.parse(k)[0]===member).map(([,r])=>r);
 const before=memberPrint(own(),c.concepts);
 const k=key(member,c.expressionId),old=records().get(k),now=new Date().toISOString();
 const value={...parsed.value,expressionId:c.expressionId,id:old?.id??`synthetic-${member}-${c.expressionId}`,createdAt:old?.createdAt??now,updatedAt:now};records().set(k,value);fixtureRemoveWishlist(member,c.expressionId);return {ok:true,value:{...value,reveal:{before,after:memberPrint(own(),c.concepts)}}};
}
export async function fixtureDeleteTasting(member:string,id:string):Promise<TastingResult<null>>{
 const context=await fixtureTastingContext(member,id);if(!context.ok)return context;records().delete(key(member,context.value.expressionId));return {ok:true,value:null};
}
export async function fixtureRecentTastings(member:string){
 const rows=[];for(const [k,record] of records())if(JSON.parse(k)[0]===member){const whisky=await fixtureWhisky(record.expressionId,'');if(whisky.state==='ready')rows.push({id:record.expressionId,name:whisky.whisky.name,tastingCount:whisky.whisky.tastingCount,phases:whisky.whisky.phases});}
 return rows.slice(-10).reverse();
}
