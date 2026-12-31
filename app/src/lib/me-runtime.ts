import {getStore} from './store.ts';
import {pagePool} from './whisky-runtime.ts';
import {tastingMember,tastingFixtures} from './tasting-runtime.ts';
import {readNotebookIdentity} from './me-store.ts';
export async function currentMember(email:string){const id=await tastingMember(email);return id?(await getStore()).member(id):null;}
export async function notebookIdentity(member:string){
 if(tastingFixtures()){
  const {fixtureOwnTastings,fixtureTastingContext}=await import('../../tests/support/fixture-tasting.ts');
  const {memberPrint}=await import('./member-print.ts');
  const own=fixtureOwnTastings(member),context=await fixtureTastingContext(member,'fixture-expression-a');
  return {ok:true,value:{snapshot:memberPrint(own,context.ok?context.value.concepts:[]),ratedCount:own.filter(t=>t.rating!==null).length}} as const;
 }
 return readNotebookIdentity(pagePool(),member);
}
