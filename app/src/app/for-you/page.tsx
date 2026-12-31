import {redirect} from 'next/navigation';
import {auth} from '../../auth';
import {ForYou} from '../../components/personal';
export default async function ForYouPage(){const session=await auth();if(!session?.user)redirect('/sign-in');return <ForYou/>;}
