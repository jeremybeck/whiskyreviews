import type {WhiskyData} from './whisky-data.ts';
import type {OwnTasting,TastingResult} from './tasting-contract.ts';
export type ShelfTab='favorites'|'wishlist'|'diary';
export interface ShelfFlags {expressionId:string;favorite:boolean;wishlist:boolean}
export interface ShelfWrite {expressionId:string;list:'favorite'|'wishlist';saved:boolean}
export interface ShelfRow {id:string;name:string;meta?:string[];tastingCount:number;phases:WhiskyData['phases'];own?:OwnTasting}
export interface ShelfPage {rows:ShelfRow[];next:string|null;labels:Record<string,string>}
export const SHELF_PAGE_SIZE=20;
export function validateShelfWrite(input:unknown):TastingResult<ShelfWrite>{
 if(!input||typeof input!=='object'||Array.isArray(input))return {ok:false,error:'INVALID_INPUT'};
 const x=input as Record<string,unknown>;
 if(Object.keys(x).length!==3||typeof x.expressionId!=='string'||!x.expressionId||x.expressionId.length>256||typeof x.list!=='string'||!['favorite','wishlist'].includes(x.list)||typeof x.saved!=='boolean')return {ok:false,error:'INVALID_INPUT'};
 return {ok:true,value:x as unknown as ShelfWrite};
}
export function shelfCursor(raw:string):{time:string;id:string}|null{
 if(!raw)return null;
 try{if(raw.length>1024)throw Error();const x=JSON.parse(Buffer.from(raw,'base64url').toString());if(!x||Object.keys(x).join()!=='time,id'||typeof x.time!=='string'||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$/.test(x.time)||new Date(x.time).toISOString()!==x.time.slice(0,23)+'Z'||typeof x.id!=='string'||!x.id||x.id.length>256)throw Error();return x;}catch{throw Error('INVALID_INPUT');}
}
