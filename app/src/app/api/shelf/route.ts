import {auth} from '../../../auth';
import {tastingMember} from '../../../lib/tasting-runtime';
import {getShelf,getShelfFlags,putShelf} from '../../../lib/shelf-runtime';
import {HttpFault,checkTastingOrigin,tastingBody,allowTastingWrite} from '../../../lib/tasting-http';
import type {ShelfTab} from '../../../lib/shelf-contract';
import type {TastingResult} from '../../../lib/tasting-contract';
const json=(value:unknown,status=200)=>Response.json(value,{status,headers:{'Cache-Control':'private, no-store','Vary':'Cookie'}});
const result=<T,>(x:TastingResult<T>)=>json(x,x.ok?200:x.error==='EXPRESSION_NOT_FOUND'?404:x.error==='UNAVAILABLE'?503:x.error==='CATALOG_CONFLICT'?409:400);
async function actor(){const session=await auth(),member=session?.user?.email?await tastingMember(session.user.email):null;if(!member)throw new HttpFault('UNAUTHENTICATED',401);return member;}
const failed=(e:unknown)=>json({ok:false,error:e instanceof HttpFault?e.code:'UNAVAILABLE'},e instanceof HttpFault?e.status:503);
export async function GET(request:Request){try{
 const member=await actor(),q=new URL(request.url).searchParams;
 if([...q.keys()].some(k=>!['expression','tab','after'].includes(k))||[...q.keys()].some(k=>q.getAll(k).length!==1))throw new HttpFault('INVALID_INPUT',400);
 if(q.has('expression')){if(q.has('tab')||q.has('after'))throw new HttpFault('INVALID_INPUT',400);return result(await getShelfFlags(member,q.get('expression')!));}
 const tab=q.get('tab')??'favorites';if(!['favorites','wishlist','diary'].includes(tab))throw new HttpFault('INVALID_INPUT',400);
 return result(await getShelf(member,tab as ShelfTab,q.get('after')??''));
 }catch(e){return failed(e);}}
export async function POST(request:Request){try{
 const member=await actor();checkTastingOrigin(request,process.env.AUTH_URL);if(!allowTastingWrite(member))throw new HttpFault('RATE_LIMITED',429);
 return result(await putShelf(member,await tastingBody(request)));
 }catch(e){return failed(e);}}
