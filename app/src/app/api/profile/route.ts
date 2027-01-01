import {auth} from '../../../auth';
import {currentMember} from '../../../lib/me-runtime';
import {personalPage,saveFirstOpen} from '../../../lib/profile-runtime';
import {HttpFault,checkTastingOrigin,tastingBody,tastingRateLimiter} from '../../../lib/tasting-http';
const allowProfileWrite=tastingRateLimiter();
const json=(value:unknown,status=200)=>Response.json(value,{status,headers:{'Cache-Control':'private, no-store','Vary':'Cookie'}});
async function actor(){const session=await auth(),member=session?.user?.email?await currentMember(session.user.email):null;if(!member)throw new HttpFault('UNAUTHENTICATED',401);return member.googleId;}
const failed=(e:unknown)=>json({ok:false,error:e instanceof HttpFault?e.code:'UNAVAILABLE'},e instanceof HttpFault?e.status:503);
export async function GET(request:Request){try{const member=await actor();if(new URL(request.url).search)throw new HttpFault('INVALID_INPUT',400);const result=await personalPage(member);return json(result,result.ok?200:503);}catch(e){return failed(e);}}
export async function POST(request:Request){try{const member=await actor();checkTastingOrigin(request,process.env.AUTH_URL);if(!allowProfileWrite(member))throw new HttpFault('RATE_LIMITED',429);const result=await saveFirstOpen(member,await tastingBody(request));return json(result,result.ok?200:result.error==='UNAVAILABLE'?503:400);}catch(e){return failed(e);}}
