import {tastingFixtures} from './tasting-runtime.ts';
import {pagePool} from './whisky-runtime.ts';
import {readPersonal,writeFirstOpen,isOnboarded} from './profile-store.ts';
export async function onboarded(member:string){if(tastingFixtures()){const {fixtureOnboarded}=await import('../../tests/support/fixture-profile.ts');return fixtureOnboarded(member);}return isOnboarded(pagePool(),member);}
export async function personalPage(member:string){if(tastingFixtures()){const {fixturePersonal}=await import('../../tests/support/fixture-profile.ts');return fixturePersonal(member);}return readPersonal(pagePool(),member);}
export async function saveFirstOpen(member:string,input:unknown){if(tastingFixtures()){const {fixtureFirstOpen}=await import('../../tests/support/fixture-profile.ts');return fixtureFirstOpen(member,input);}return writeFirstOpen(pagePool(),member,input);}
