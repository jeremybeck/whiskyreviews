import {fixtureMembers,fixtureStore} from './fixture-store.ts';
import {fixtureOwnTastings,fixtureTastingContext} from './fixture-tasting.ts';
import {friendPhases,friendInitials,safeFriendName,sharedWords,ratingTenths,phaseMap,type FriendsData,type FriendTasting} from '../../src/lib/friends.ts';
import {shelfCursor} from '../../src/lib/shelf-contract.ts';
export async function fixtureFriends(member:string,id:string,after=''){
 const actor=await fixtureStore.member(member);if(!actor||!await fixtureStore.allowed(actor.email))return {ok:false,error:'UNAUTHENTICATED'} as const;
 const context=await fixtureTastingContext(member,id==='fixture-loading'?'fixture-expression-a':id);if(!context.ok)return context;
 let cursor:ReturnType<typeof shelfCursor>;try{cursor=shelfCursor(after);}catch{return {ok:false,error:'INVALID_INPUT'} as const;}
 const all:{t:ReturnType<typeof fixtureOwnTastings>[number];author:NonNullable<Awaited<ReturnType<typeof fixtureStore.member>>>}[]=[];
 for(const author of fixtureMembers())if(author.googleId!==member&&await fixtureStore.allowed(author.email))for(const t of fixtureOwnTastings(author.googleId))if(t.expressionId===(id==='fixture-loading'?id:context.value.expressionId))all.push({t,author});
 all.sort((a,b)=>b.t.updatedAt.localeCompare(a.t.updatedAt)||(a.t.id<b.t.id?-1:a.t.id>b.t.id?1:0));
 const project=({t,author}:typeof all[number]):FriendTasting=>{const name=safeFriendName(author.displayName);return {id:t.id,name,initials:friendInitials(name),rating:t.rating,picks:t.picks,words:phaseMap(p=>sharedWords(t.words[p])),createdAt:t.createdAt};};
 const time=(t:typeof all[number]['t'])=>t.updatedAt.replace('Z','000Z');
 const selected=all.filter(({t})=>!cursor||time(t)<cursor.time||time(t)===cursor.time&&t.id>cursor.id),rows=selected.slice(0,10).map(project),last=selected.slice(0,10).at(-1);
 const value:FriendsData={total:all.length,ratingTenths:ratingTenths(all.reduce((n,{t})=>n+t.rating*2,0),all.length),rows,phases:friendPhases(all.map(({t})=>t),context.value.concepts),pagePhases:friendPhases(rows,context.value.concepts),labels:Object.fromEntries(context.value.concepts.map(c=>[c.concept_id,c.label])),next:selected.length>10&&last?Buffer.from(JSON.stringify({time:time(last.t),id:last.t.id})).toString('base64url'):null};
 return {ok:true,value} as const;
}
