import { redirect } from 'next/navigation';
import { auth } from '../auth';
import { CatalogPage } from '../components/catalog-page';
import { catalogInput, type CatalogParams } from '../lib/catalog-navigation';
export default async function Discover({searchParams}:{searchParams:Promise<CatalogParams>}){
 const session=await auth();if(!session?.user)redirect('/sign-in');
 return <CatalogPage input={catalogInput(await searchParams)} name={session.user.name} email={session.user.email}/>;
}
