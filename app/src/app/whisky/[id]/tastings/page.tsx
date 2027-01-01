import {redirect,notFound} from 'next/navigation';
import {tastingMember} from '../../../../lib/tasting-runtime';
import {getFriends} from '../../../../lib/friends-runtime';
import {auth} from '../../../../auth';
import {getWhisky} from '../../../../lib/whisky-runtime';
import {tastingsView,allTastingsUrl,tastingsWhiskyUrl} from '../../../../lib/tastings-navigation';
import type {CatalogParams} from '../../../../lib/catalog-navigation';
import {AllTastings,AllTastingsState} from '../../../../components/all-tastings';
export default async function TastingsPage({params,searchParams}:{params:Promise<{id:string}>;searchParams:Promise<CatalogParams>}){
 const session=await auth();if(!session?.user)redirect('/sign-in');
 const {id}=await params,view=tastingsView(await searchParams);
 const result=await getWhisky(id,view.after);
 if(result.state==='not_found')notFound();
 if(result.state!=='ready')return <AllTastingsState kind={result.state} backLabel="← Whisky" backHref={tastingsWhiskyUrl(id,view)} retryHref={allTastingsUrl(id,view)}/>;
 if(result.whisky.id!==id)redirect(allTastingsUrl(result.whisky.id,view));
 const member=session.user.email?await tastingMember(session.user.email):null,shared=member?await getFriends(member,result.whisky.id,view.friendsAfter??''):null;
 return <AllTastings friends={shared?.ok?shared.value:null} friendsUnavailable={!shared?.ok} data={result.whisky} view={view}/>;
}
