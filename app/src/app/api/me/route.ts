import {auth} from '../../../auth';
import {getStore} from '../../../lib/store';
import {currentMember} from '../../../lib/me-runtime';
import {validateMemberName} from '../../../lib/member-name';
import {HttpFault,checkTastingOrigin,tastingBody,tastingRateLimiter} from '../../../lib/tasting-http';
// This budget is intentionally independent of tasting and Shelf writes.
const allowNameWrite=tastingRateLimiter();
const json=(value:unknown,status=200)=>Response.json(value,{status,headers:{'Cache-Control':'private, no-store','Vary':'Cookie'}});
export async function POST(request:Request){try{
 const session=await auth(),member=session?.user?.email?await currentMember(session.user.email):null;
 if(!member)throw new HttpFault('UNAUTHENTICATED',401);
 checkTastingOrigin(request,process.env.AUTH_URL);if(!allowNameWrite(member.googleId))throw new HttpFault('RATE_LIMITED',429);
 const parsed=validateMemberName(await tastingBody(request));if(!parsed.ok)return json(parsed,400);
 const saved=await (await getStore()).updateDisplayName(member.googleId,parsed.value);
 return saved?json({ok:true,value:{displayName:parsed.value}}):json({ok:false,error:'UNAUTHENTICATED'},401);
 }catch(e){return json({ok:false,error:e instanceof HttpFault?e.code:'UNAVAILABLE'},e instanceof HttpFault?e.status:503);}}
