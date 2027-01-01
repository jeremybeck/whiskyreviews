import {onboarded} from '../lib/profile-runtime';
import {currentMember} from '../lib/me-runtime';
import { redirect } from 'next/navigation';
import { auth } from '../auth';
import { CatalogPage } from '../components/catalog-page';
import { catalogInput, type CatalogParams } from '../lib/catalog-navigation';
export default async function Discover({searchParams}:{searchParams:Promise<CatalogParams>}){
 const session=await auth();if(!session?.user)redirect('/sign-in');
 const member=session.user.email?await currentMember(session.user.email):null;if(member&&!await onboarded(member.googleId))redirect('/first-open');
 return <CatalogPage input={catalogInput(await searchParams)} name={session.user.name}/>;
}
