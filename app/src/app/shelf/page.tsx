import {redirect} from 'next/navigation';
import {auth} from '../../auth';
import {Shelf} from '../../components/shelf';
export default async function ShelfPage(){if(!(await auth())?.user)redirect('/sign-in');return <Shelf/>;}
