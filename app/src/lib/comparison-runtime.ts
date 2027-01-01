import {tastingFixtures} from './tasting-runtime.ts';
import {pagePool} from './whisky-runtime.ts';
import {readComparison} from './comparison-store.ts';
import type {Concept} from './whisky-data.ts';
export async function getComparison(member:string,concepts:Concept[]){
 if(tastingFixtures()){
  const {fixtureComparison}=await import('../../tests/support/fixture-comparison.ts');
  return fixtureComparison(member,concepts);
 }
 return readComparison(pagePool(),member,concepts);
}
