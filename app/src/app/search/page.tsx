import { redirect } from 'next/navigation';
import { auth } from '../../auth';
import { CatalogPage } from '../../components/catalog-page';
import { catalogInput, type CatalogParams } from '../../lib/catalog-navigation';
export default async function Search({searchParams}:{searchParams:Promise<CatalogParams>}){
 const session=await auth();if(!session?.user)redirect('/sign-in');
 const input=catalogInput(await searchParams,'search');if(!input.q)redirect('/');
 return <CatalogPage input={input}/>;
}
