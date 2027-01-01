import {redirect} from 'next/navigation';
import {auth} from '../../auth';
import {FirstOpen} from '../../components/personal';
export default async function FirstOpenPage(){const session=await auth();if(!session?.user)redirect('/sign-in');return <FirstOpen name={session.user.name??'Whisky friend'}/>;}
