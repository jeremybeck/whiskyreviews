import {auth} from '../../../auth';
import {getTastingContext,tastingMember,putTasting,removeTasting} from '../../../lib/tasting-runtime';
import {HttpFault,checkTastingOrigin,tastingBody,allowTastingWrite} from '../../../lib/tasting-http';
import type {TastingErrorCode,TastingResult} from '../../../lib/tasting-contract';
const json=(value:unknown,status=200)=>Response.json(value,{status,headers:{'Cache-Control':'private, no-store','Vary':'Cookie'}});
function result<T>(value:TastingResult<T>){return json(value,value.ok?200:value.error==='EXPRESSION_NOT_FOUND'?404:value.error==='UNAVAILABLE'?503:value.error==='CATALOG_CHANGED'||value.error==='CATALOG_CONFLICT'?409:400);}
async function actor(){const session=await auth();if(!session?.user?.email)throw new HttpFault('UNAUTHENTICATED',401);const member=await tastingMember(session.user.email);if(!member)throw new HttpFault('UNAUTHENTICATED',401);return member;}
function failed(error:unknown){return json({ok:false,error:error instanceof HttpFault?error.code:'UNAVAILABLE' as TastingErrorCode},error instanceof HttpFault?error.status:503);}
export async function GET(request:Request){try{const member=await actor(),id=new URL(request.url).searchParams.get('expression')??'';return result(await getTastingContext(member,id));}catch(error){return failed(error);}}
export async function POST(request:Request){try{
 const member=await actor();checkTastingOrigin(request,process.env.AUTH_URL);if(!allowTastingWrite(member))throw new HttpFault('RATE_LIMITED',429);
 return result(await putTasting(member,await tastingBody(request)));
 }catch(error){return failed(error);}}
export async function DELETE(request:Request){try{
 const member=await actor();checkTastingOrigin(request,process.env.AUTH_URL);if(!allowTastingWrite(member))throw new HttpFault('RATE_LIMITED',429);
 const body=await tastingBody(request);if(!body||typeof body!=='object'||Array.isArray(body)||Object.keys(body).join()!=='expressionId'||!('expressionId' in body)||typeof body.expressionId!=='string')throw new HttpFault('INVALID_INPUT',400);
 return result(await removeTasting(member,body.expressionId));
 }catch(error){return failed(error);}}
