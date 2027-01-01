import {fixtureTastingContext,fixtureOwnTastings} from './fixture-tasting.ts';
import {shelfCursor,SHELF_PAGE_SIZE,validateShelfWrite,type ShelfFlags,type ShelfPage,type ShelfTab} from '../../src/lib/shelf-contract.ts';
import type {TastingResult} from '../../src/lib/tasting-contract.ts';
const shared=globalThis as typeof globalThis & {__shelfFixtures?:Map<string,{member:string;id:string;list:string;time:string}>};
const records=()=>shared.__shelfFixtures??=new Map();const key=(member:string,id:string,list:string)=>JSON.stringify([member,id,list]);
export const fixtureShelfIds=(member:string)=>[...records().values()].filter(r=>r.member===member).map(r=>r.id);
export function fixtureRemoveWishlist(member:string,id:string){records().delete(key(member,id,'wishlist'));}
export async function fixtureShelfFlags(member:string,id:string):Promise<TastingResult<ShelfFlags>>{
 const c=await fixtureTastingContext(member,id);if(!c.ok)return c;id=c.value.expressionId;
 return {ok:true,value:{expressionId:id,favorite:records().has(key(member,id,'favorite')),wishlist:records().has(key(member,id,'wishlist'))}};
}
export async function fixtureWriteShelf(member:string,input:unknown):Promise<TastingResult<ShelfFlags>>{
 const parsed=validateShelfWrite(input);if(!parsed.ok)return parsed;const c=await fixtureTastingContext(member,parsed.value.expressionId);if(!c.ok)return c;
 const {list,saved}=parsed.value,id=c.value.expressionId,k=key(member,id,list);if(saved){if(!records().has(k))records().set(k,{member,id,list,time:new Date().toISOString().replace('Z','000Z')});}else records().delete(k);
 return fixtureShelfFlags(member,id);
}
export async function fixtureShelf(member:string,tab:ShelfTab,after=''):Promise<TastingResult<ShelfPage>>{
 let cursor:ReturnType<typeof shelfCursor>;try{cursor=shelfCursor(after);}catch{return {ok:false,error:'INVALID_INPUT'};}
 const own=fixtureOwnTastings(member),source=tab==='diary'?own.map(t=>({id:t.expressionId,time:t.createdAt.replace('Z','000Z')})):[...records().values()].filter(r=>r.member===member&&r.list===(tab==='favorites'?'favorite':'wishlist'));
 const sorted=source.sort((a,b)=>a.time>b.time?-1:a.time<b.time?1:a.id>b.id?-1:a.id<b.id?1:0).filter(r=>!cursor||r.time<cursor.time||r.time===cursor.time&&r.id<cursor.id),rows: ShelfPage['rows']=[];let labels:Record<string,string>={};
 for(const r of sorted.slice(0,SHELF_PAGE_SIZE)){const c=await fixtureTastingContext(member,r.id);if(!c.ok)return c;const {fixtureWhisky}=await import('./fixture-whisky.ts');const w=await fixtureWhisky(r.id,'');if(w.state!=='ready')return {ok:false,error:'UNAVAILABLE'};
  const {choiceLabel}=await import('../../src/lib/tasting-contract.ts');labels=Object.fromEntries(c.value.concepts.map(t=>[t.concept_id,choiceLabel(t)]));rows.push({id:r.id,name:w.whisky.name,meta:w.whisky.facts,tastingCount:w.whisky.tastingCount,phases:w.whisky.phases,...(tab==='diary'?{own:c.value.own!}:{})});}
 const last=sorted.slice(0,SHELF_PAGE_SIZE).at(-1);return {ok:true,value:{rows,labels,next:sorted.length>SHELF_PAGE_SIZE&&last?Buffer.from(JSON.stringify({time:last.time,id:last.id})).toString('base64url'):null}};
}
