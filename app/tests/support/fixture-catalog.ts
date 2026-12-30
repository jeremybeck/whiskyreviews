import { FAMILIES, type Family, type PhaseData, type WhiskyData } from '../../src/lib/whisky-data.ts';
import { poolRatings } from '../../src/lib/pooled-rating.ts';
import { decodeCatalogCursor, encodeCatalogCursor, type CatalogResult } from '../../src/lib/catalog-reader.ts';
import type { CatalogInput } from '../../src/lib/catalog-navigation.ts';
import { closeNameDistance } from '../../src/lib/catalog-search.ts';
const hash='synthetic-catalog-generation';
export function catalogWhisky(index:number):WhiskyData {
 const id=`fixture-catalog-${String(index).padStart(3,'0')}`,name=['Synthetic Oak 16','Synthetic Oak 8','Synthetic Oak Distillers Edition'][index]??`Synthetic Reserve ${String(index).padStart(2,'0')}`;
 const tastingCount=[52,40,32][index]??45-index,dominant=FAMILIES[index%3],label=dominant[0].toUpperCase()+dominant.slice(1);
 const phase=():PhaseData=>({total:tastingCount,families:Object.fromEntries(FAMILIES.map(f=>[f,f===dominant?tastingCount:0])) as Record<Family,number>,notes:[{id:dominant,label,level:'family',family:dominant,parent:null,count:tastingCount,directCount:0}]});
 const ratings=index%4?[{scale_min:0,scale_max:100,n:Math.min(tastingCount,3),mean:80,median:80}]:[];
 return {id,name,facts:index%5?['12 years','Synthetic Producer']:[],tastingCount,phases:{nose:phase(),palate:phase(),finish:phase()},ratings,pooledRating:poolRatings(ratings),reviews:[],labels:{[dominant]:label},hasMore:false,nextCursor:null};
}
const source=Array.from({length:45},(_,i)=>catalogWhisky(i));
export async function fixtureCatalog(input:CatalogInput):Promise<CatalogResult> {
 if(input.q==='fixture-error')return {state:'error'};
 if(input.q==='fixture-not-loaded')return {state:'not_loaded'};
 if(input.q==='fixture-loading')await new Promise(r=>setTimeout(r,4000));
 let data=[...source],closeNames=false,capped=false,restarted=false,nextCursor:string|null=null;
 if(input.mode==='search'){
  const tokens=input.q.normalize('NFKC').toLowerCase().trim().split(/\s+/);
  data=data.filter(d=>tokens.every(t=>(d.name+' '+d.facts.join(' ')).toLowerCase().includes(t)));
  if(!data.length){data=source.filter(d=>closeNameDistance(tokens,d.name.toLowerCase())!==null);closeNames=!!data.length;}
  data.sort((a,b)=>Number(b.name.toLowerCase()===input.q.toLowerCase())-Number(a.name.toLowerCase()===input.q.toLowerCase()) || b.tastingCount-a.tastingCount || a.name.localeCompare(b.name));capped=data.length>25;data=data.slice(0,25);
 }else{
  data=data.filter(d=>!input.family || d.phases.nose.families[input.family]>0);
  data.sort((a,b)=>(input.sort==='a-z'?0:b.tastingCount-a.tastingCount) || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
  const c=decodeCatalogCursor(input.after,hash,input);restarted=!!input.after;if(c){const i=data.findIndex(d=>d.id===c.id&&d.tastingCount===c.n&&d.name.toLowerCase()===c.key);if(i>=0){data=data.slice(i+1);restarted=false;}}
  if(data.length>20){const last=data[19];nextCursor=encodeCatalogCursor({expression_id:last.id,name_key:last.name.toLowerCase(),review_count:last.tastingCount},hash,input);}
  data=data.slice(0,20);
 }
 return {state:'ready',rows:data.map(d=>({id:d.id,name:d.name,meta:d.facts,tastingCount:d.tastingCount,pooledRating:d.pooledRating,phases:d.phases})),closeNames,capped,restarted,nextCursor};
}
