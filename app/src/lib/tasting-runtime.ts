import {getStore} from './store.ts';
import {googleDisplayName} from './member-name.ts';
import {pagePool} from './whisky-runtime.ts';
import {readTastingContext,saveTasting,deleteTasting} from './tasting-store.ts';
import type {TastingResult,TastingContext,SavedTasting} from './tasting-contract.ts';
export const tastingFixtures=()=>process.env.DRAMMERLY_E2E==='1'&&process.env.NODE_ENV!=='production';
export async function tastingMember(email:string):Promise<string|null>{
 if(tastingFixtures()){const {fixtureMemberByEmail}=await import('../../tests/support/fixture-store.ts');return fixtureMemberByEmail(email)?.googleId??null;}
 return (await pagePool().query('SELECT google_id FROM app_user WHERE email=$1',[email])).rows[0]?.google_id??null;
}
export async function getTastingContext(member:string,id:string):Promise<TastingResult<TastingContext>>{
 const result=tastingFixtures()?await (await import('../../tests/support/fixture-tasting.ts')).fixtureTastingContext(member,id):await readTastingContext(pagePool(),member,id);
 if(!result.ok)return result;
 const actor=await (await getStore()).member(member);return {...result,value:{...result.value,displayName:googleDisplayName(actor?.displayName)}};
}
export async function putTasting(member:string,input:unknown):Promise<TastingResult<SavedTasting>>{
 if(tastingFixtures()){const {fixtureSaveTasting}=await import('../../tests/support/fixture-tasting.ts');return fixtureSaveTasting(member,input);}
 return saveTasting(pagePool(),member,input);
}
export async function removeTasting(member:string,id:string):Promise<TastingResult<null>>{
 if(tastingFixtures()){const {fixtureDeleteTasting}=await import('../../tests/support/fixture-tasting.ts');return fixtureDeleteTasting(member,id);}
 return deleteTasting(pagePool(),member,id);
}
export async function tastingChoices(member:string,q:string){
 if(!q.trim()){
  if(tastingFixtures()){const {fixtureRecentTastings}=await import('../../tests/support/fixture-tasting.ts');return {ok:true,value:await fixtureRecentTastings(member)} as const;}
  const {recentTastingChoices}=await import('./tasting-store.ts');return recentTastingChoices(pagePool(),member);
 }
 const {getCatalog}=await import('./catalog-runtime.ts'),{catalogInput}=await import('./catalog-navigation.ts');
 const result=await getCatalog(catalogInput({q},'search'));
 return result.state==='ready'?{ok:true,value:result.rows.map(r=>({id:r.id,name:r.name,tastingCount:r.tastingCount,phases:r.phases}))} as const:{ok:false,error:'UNAVAILABLE'} as const;
}
