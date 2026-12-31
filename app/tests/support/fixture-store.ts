import type { AuthStore, Member } from "../../src/lib/store.ts";
const shared=globalThis as typeof globalThis & {__drammerlyFixtureMembers?:Map<string,Member>};
const members=()=>shared.__drammerlyFixtureMembers??=new Map([
 ["google-fixture",{googleId:"google-fixture",email:"invited@example.test",displayName:"Alex"}],
 ["google-other",{googleId:"google-other",email:"other@example.test",displayName:"Morgan"}],
]);
// Local synthetic state only. Production getStore explicitly rejects DRAMMERLY_E2E.
export const fixtureStore: AuthStore = {
 async allowed(email){return ["invited@example.test","other@example.test"].includes(email);},
 async saveMember(member){const old=members().get(member.googleId);members().set(member.googleId,old?{...old,email:member.email}:member);},
 async member(id){return members().get(id)??null;},
 async updateDisplayName(id,displayName){const old=members().get(id);if(!old)return false;members().set(id,{...old,displayName});return true;},
};
