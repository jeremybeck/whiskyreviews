import {fixtureStore} from './fixture-store.ts';
import {fixtureOwnTastings} from './fixture-tasting.ts';
import {memberComparison} from '../../src/lib/bottle-comparison.ts';
import type {Concept} from '../../src/lib/whisky-data.ts';
export async function fixtureComparison(member:string,concepts:Concept[]){
 const actor=await fixtureStore.member(member);
 if(!actor||!await fixtureStore.allowed(actor.email))return {ok:false,error:'UNAUTHENTICATED'} as const;
 if(member==='google-compare-error')return {ok:false,error:'UNAVAILABLE'} as const;
 if(member==='google-compare-loading')await new Promise(resolve=>setTimeout(resolve,2500));
 return {ok:true,value:memberComparison(fixtureOwnTastings(member),concepts)} as const;
}
