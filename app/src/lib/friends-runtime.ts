import {tastingFixtures} from './tasting-runtime.ts';
import {pagePool} from './whisky-runtime.ts';
import {readFriends} from './friends-store.ts';
export async function getFriends(member:string,id:string,after=''){
 if(tastingFixtures()){const {fixtureFriends}=await import('../../tests/support/fixture-friends.ts');return fixtureFriends(member,id,after);}
 return readFriends(pagePool(),member,id,after);
}
