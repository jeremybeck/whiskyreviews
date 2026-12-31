import {redirect} from 'next/navigation';
import {auth,signOut} from '../../auth';
import {Me} from '../../components/me';
import {currentMember,notebookIdentity} from '../../lib/me-runtime';
import {googleDisplayName} from '../../lib/member-name';
export default async function MePage(){
 const session=await auth();if(!session?.user?.email)redirect('/sign-in');
 const member=await currentMember(session.user.email);if(!member)redirect('/sign-in');
 const identity=await notebookIdentity(member.googleId);
 return <Me displayName={googleDisplayName(member.displayName)} identity={identity.ok?identity.value:null}><footer className="me-sign-out"><div><p className="subtle">Signed in with Google</p><p>{member.email}</p></div><form data-tasting-sign-out action={async()=>{'use server';await signOut({redirectTo:'/'});}}><button className="catalog-quiet-button" type="submit">Sign out</button></form></footer></Me>;
}
