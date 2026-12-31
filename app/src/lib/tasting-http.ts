import {MAX_TASTING_BYTES,type TastingErrorCode} from './tasting-contract.ts';
export class HttpFault extends Error{constructor(readonly code:TastingErrorCode,readonly status:number){super(code);}}
export function checkTastingOrigin(request:Request,canonicalUrl:string|undefined){
 const expected=new URL(canonicalUrl||request.url).origin;
 if(request.headers.get('origin')!==expected||request.headers.get('sec-fetch-site')==='cross-site')throw new HttpFault('FORBIDDEN',403);
 if(request.headers.get('content-type')?.split(';')[0].trim()!=='application/json')throw new HttpFault('INVALID_INPUT',415);
}
export async function tastingBody(request:Request):Promise<unknown>{
 const length=request.headers.get('content-length');if(length&&(!/^\d+$/.test(length)||Number(length)>MAX_TASTING_BYTES))throw new HttpFault('TOO_LARGE',413);
 const reader=request.body?.getReader();if(!reader)throw new HttpFault('INVALID_INPUT',400);
 const chunks:Uint8Array[]=[];let total=0;
 try{while(true){const {value,done}=await reader.read();if(done)break;total+=value.length;if(total>MAX_TASTING_BYTES){await reader.cancel();throw new HttpFault('TOO_LARGE',413);}chunks.push(value);}}
 finally{reader.releaseLock();}
 const all=new Uint8Array(total);let offset=0;for(const chunk of chunks){all.set(chunk,offset);offset+=chunk.length;}
 try{return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(all));}catch{throw new HttpFault('INVALID_INPUT',400);}
}
// Bounded per-process budget; identity comes from the authenticated session, never the request body/IP.
export function tastingRateLimiter(){
 const buckets=new Map<string,{start:number;n:number}>();
 return (member:string,now=Date.now())=>{
  for(const [id,b] of buckets)if(now-b.start>=60000)buckets.delete(id);
  const b=buckets.get(member);if(b){if(b.n>=60)return false;b.n++;return true;}
  if(buckets.size>=1000)return false;buckets.set(member,{start:now,n:1});return true;
 };
}
export const allowTastingWrite=tastingRateLimiter();
