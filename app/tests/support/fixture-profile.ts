import {catalogWhisky} from './fixture-catalog.ts';
import {fixtureOwnTastings,fixtureTastingContext} from './fixture-tasting.ts';
import {fixtureShelfIds} from './fixture-shelf.ts';
import {fixtureStore} from './fixture-store.ts';
import {buildSimilarityIndex} from '../../src/lib/whisky-similarity.ts';
import {personalRecommendations,startingPool,seedBottle} from '../../src/lib/personal-scorer.ts';
import {validateFirstOpen} from '../../src/lib/profile-contract.ts';
const shared=globalThis as typeof globalThis & {__fixtureProfiles?:Map<string,string[]>};
const records=()=>shared.__fixtureProfiles??=new Map<string,string[]>();
const bottles=Array.from({length:45},(_,i)=>({...catalogWhisky(i),meta:[]}));
const index=buildSimilarityIndex(bottles);
export const fixtureOnboarded=(member:string)=>records().has(member)||['google-fixture','google-other'].includes(member);
export async function fixtureFirstOpen(member:string,input:unknown){
 const parsed=validateFirstOpen(input);if(!parsed.ok)return parsed;
 if(parsed.value.picks.some(id=>!startingPool(index).some(b=>b.id===id)))return {ok:false,error:'INVALID_INPUT'} as const;
 if(parsed.value.displayName&&!await fixtureStore.updateDisplayName(member,parsed.value.displayName))return {ok:false,error:'UNAUTHENTICATED'} as const;
 if(!parsed.value.skip||!records().has(member))records().set(member,parsed.value.picks);return {ok:true,value:null} as const;
}
export async function fixturePersonal(member:string){
 const picks=records().get(member)??[],own=fixtureOwnTastings(member),c=await fixtureTastingContext(member,'fixture-expression-a');
 const page=personalRecommendations({tastings:own,picks,excluded:fixtureShelfIds(member),concepts:c.ok?c.value.concepts:[],redirects:new Map()},index);
 return {ok:true,value:{page,preview:seedBottle(bottles.filter(b=>picks.includes(b.id))),pool:startingPool(index),picks}} as const;
}
