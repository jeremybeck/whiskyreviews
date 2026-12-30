import { FAMILIES, type Family } from "./whisky-data";
export type CatalogSort="most-tasted"|"a-z";
export interface CatalogInput {mode:"discover"|"search";q:string;family:Family|"";sort:CatalogSort;after:string}
export type CatalogParams=Record<string,string|string[]|undefined>;
export function catalogInput(params:CatalogParams,mode:CatalogInput['mode']='discover'):CatalogInput {
 const text=(key:string,max:number)=>typeof params[key]==='string' && params[key].length<=max ? params[key] as string : '';
 const family=text('family',20);
 // Preserve that a malformed/oversized cursor was supplied so the reader can announce a reset.
 const after=params.after===undefined?'':typeof params.after==='string'&&params.after.length<=1200?params.after:'!';
 return {mode,q:text('q',256).trim(),family:mode==='discover' && FAMILIES.includes(family as Family)?family as Family:'',sort:text('sort',20)==='a-z'?'a-z':'most-tasted',after:mode==='discover'?after:''};
}
export function catalogUrl(input:CatalogInput,changes:Partial<CatalogInput>={}):string {
 const v={...input,...changes},p=new URLSearchParams();
 if(v.mode==='search'){if(v.q)p.set('q',v.q);return '/search'+(p.size?'?'+p:'');}
 if(v.family)p.set('family',v.family);if(v.sort==='a-z')p.set('sort',v.sort);if(v.after)p.set('after',v.after);
 return '/'+(p.size?'?'+p:'');
}
export function catalogPosition(hash:string):{row:string;y?:number}|null {
 if(hash.startsWith('#catalog-row-') && hash.length<=800)return {row:hash.slice(13)};
 const p=new URLSearchParams(hash.replace(/^#/,'')),row=p.get('row'),y=p.get('y');
 if(!row || row.length>256 || /[\u0000-\u001f]/.test(row) || !y || !/^\d{1,8}$/.test(y) || [...p.keys()].some(k=>k!=='row'&&k!=='y'))return null;
 return {row:encodeURIComponent(row),y:Math.min(Number(y),10000000)};
}
/** A local catalog view only; never a caller-supplied redirect to another route/origin. */
export function catalogFrom(value:unknown):string {
 if(typeof value!=='string' || value.length>2400 || !value.startsWith('/') || value.startsWith('//') || /[\\\u0000-\u0020]/.test(value))return '/';
 try{
  const u=new URL(value,'https://catalog.invalid');if(u.origin!=='https://catalog.invalid' || !['/','/search'].includes(u.pathname))return '/';
  const params:CatalogParams={};for(const key of ['q','family','sort','after']){const all=u.searchParams.getAll(key);if(all.length===1)params[key]=all[0];}
  const input=catalogInput(params,u.pathname==='/search'?'search':'discover');
  if(input.mode==='search' && !input.q)return '/';
  return catalogUrl(input)+(catalogPosition(u.hash)?u.hash:'');
 }catch{return '/';}
}
