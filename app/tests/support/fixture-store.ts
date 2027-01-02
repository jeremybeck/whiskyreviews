import type { AuthStore, Member } from "../../src/lib/store.ts";
const shared=globalThis as typeof globalThis & {__drammerlyFixtureMembers?:Map<string,Member>};
const firstMembers=[...['360','390','412','1280'].flatMap(w=>['light','dark'].map(t=>`compare-${w}-${t}`)),...['360','390','412','1280'].flatMap(w=>['light','dark'].map(t=>`first-${w}-${t}`)),'first-skip','first-api','personal-reader','personal-tastings','friends-viewer','friends-sam','friends-lena','friends-uninvited','compare-viewer','compare-other','compare-error','compare-loading','notes-owner','notes-reader'];
const members=()=>shared.__drammerlyFixtureMembers??=new Map([
 ["google-fixture",{googleId:"google-fixture",email:"invited@example.test",displayName:"Alex"}],
 ["google-other",{googleId:"google-other",email:"other@example.test",displayName:"Morgan"}],
 ...firstMembers.map(key=>[`google-${key}`,{googleId:`google-${key}`,email:`${key}@example.test`,displayName:key==='friends-sam'?'Sam Example':key==='friends-lena'?'Lena Example':'Alex'}] as [string,Member]),
]);
export const fixtureMembers=()=>[...members().values()];
export const fixtureMemberByEmail=(email:string)=>[...members().values()].find(m=>m.email===email)??null;
// Local synthetic state only. Production getStore explicitly rejects DRAMMERLY_E2E.
export const fixtureStore: AuthStore = {
 async allowed(email){return email!=='friends-uninvited@example.test'&&!!fixtureMemberByEmail(email);},
 async saveMember(member){const old=members().get(member.googleId);members().set(member.googleId,old?{...old,email:member.email}:member);},
 async member(id){return members().get(id)??null;},
 async updateDisplayName(id,displayName){const old=members().get(id);if(!old)return false;members().set(id,{...old,displayName});return true;},
};
