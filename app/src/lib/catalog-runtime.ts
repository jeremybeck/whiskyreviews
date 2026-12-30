import { readCatalog } from './catalog-reader.ts';
import { pagePool } from './whisky-runtime.ts';
import type { CatalogInput } from './catalog-navigation.ts';
export async function getCatalog(input:CatalogInput){
 if(process.env.DRAMMERLY_E2E==='1' && process.env.NODE_ENV!=='production'){
  const {fixtureCatalog}=await import('../../tests/support/fixture-catalog.ts');return fixtureCatalog(input);
 }
 try{return await readCatalog(pagePool(),input);}catch{return {state:'error'} as const;}
}
