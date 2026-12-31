import {pagePool} from './whisky-runtime.ts';
import {tastingFixtures} from './tasting-runtime.ts';
import {readShelf,readShelfFlags,writeShelf} from './shelf-store.ts';
import type {ShelfTab} from './shelf-contract.ts';
export async function getShelf(member:string,tab:ShelfTab,after=''){
 if(tastingFixtures()){const {fixtureShelf}=await import('../../tests/support/fixture-shelf.ts');return fixtureShelf(member,tab,after);}
 return readShelf(pagePool(),member,tab,after);
}
export async function getShelfFlags(member:string,id:string){
 if(tastingFixtures()){const {fixtureShelfFlags}=await import('../../tests/support/fixture-shelf.ts');return fixtureShelfFlags(member,id);}
 return readShelfFlags(pagePool(),member,id);
}
export async function putShelf(member:string,input:unknown){
 if(tastingFixtures()){const {fixtureWriteShelf}=await import('../../tests/support/fixture-shelf.ts');return fixtureWriteShelf(member,input);}
 return writeShelf(pagePool(),member,input);
}
