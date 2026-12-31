import {auth} from '../../../auth';
import {tastingMember,tastingChoices} from '../../../lib/tasting-runtime';
const json=(data:unknown,status=200)=>Response.json(data,{status,headers:{'Cache-Control':'private, no-store','Vary':'Cookie'}});
export async function GET(request:Request){try{
 const session=await auth();if(!session?.user?.email)return json({ok:false,error:'UNAUTHENTICATED'},401);
 const member=await tastingMember(session.user.email);if(!member)return json({ok:false,error:'UNAUTHENTICATED'},401);
 const q=new URL(request.url).searchParams.get('q')??'';if(q.length>256)return json({ok:false,error:'INVALID_INPUT'},400);
 const result=await tastingChoices(member,q);return json(result,result.ok?200:503);
 }catch{return json({ok:false,error:'UNAVAILABLE'},503);}}
