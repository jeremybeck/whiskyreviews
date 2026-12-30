import type { Pool, PoolClient } from "pg";
import { Buffer } from "node:buffer";
import { nameKey, CATALOG_SCHEMA_VERSION } from "./catalog-contract.ts";
import { FAMILIES, PHASES, type Family, type Phase, type PhaseData, type WhiskyData, type RatingSummary } from "./whisky-data.ts";
import { poolRatings, type PooledRating } from "./pooled-rating.ts";
import { closeNameDistance } from "./catalog-search.ts";
import type { CatalogInput } from "./catalog-navigation.ts";
export interface CatalogCard {id:string;name:string;meta:string[];tastingCount:number;pooledRating:PooledRating|null;phases:WhiskyData['phases']}
export type CatalogResult={state:'ready';rows:CatalogCard[];nextCursor:string|null;capped:boolean;closeNames:boolean;restarted:boolean}|{state:'not_loaded'}|{state:'error'};
interface LightRow {expression_id:string;name_key:string;review_count:number}
interface ProfileRow extends LightRow {display_name:string;card:{age_status:string;age_years:number|null;producers:{display_name:string;role:string}[]};profile:{ratings:RatingSummary[];fingerprints:{phase:string;phase_review_count:number;concept_counts:{concept_id:string;count:number}[]}[]}}
export const CATALOG_PAGE_SIZE=20,SEARCH_LIMIT=25,FUZZY_NAME_LIMIT=2000;
interface Cursor {v:1;hash:string;sort:string;family:string;n:number;key:string;id:string}
export function encodeCatalogCursor(row:LightRow,hash:string,input:CatalogInput):string {
 return Buffer.from(JSON.stringify({v:1,hash,sort:input.sort,family:input.family,n:row.review_count,key:row.name_key,id:row.expression_id})).toString('base64url');
}
export function decodeCatalogCursor(value:string,hash:string,input:CatalogInput):Cursor|null {
 if(!value || value.length>1200 || !/^[A-Za-z0-9_-]+$/.test(value))return null;
 try{const text=Buffer.from(value,'base64url').toString('utf8');if(Buffer.from(text).toString('base64url')!==value)return null;const x=JSON.parse(text);
  if(Object.keys(x).sort().join()!=='family,hash,id,key,n,sort,v' || x.v!==1 || x.hash!==hash || x.sort!==input.sort || x.family!==input.family || !Number.isSafeInteger(x.n) || x.n<0 || x.n>2147483647 || typeof x.id!=='string' || !x.id || x.id.length>256 || typeof x.key!=='string' || !x.key || x.key.length>256 || /[\u0000-\u001f]/.test(x.id+x.key))return null;
  return x;
 }catch{return null;}
}
export function catalogCard(row:ProfileRow):CatalogCard {
 const age=row.card.age_status==='stated' && row.card.age_years!==null?`${row.card.age_years} years`:row.card.age_status==='nas'?'No age statement':null;
 const producers=[...new Set(row.card.producers.map(p=>p.display_name).filter(Boolean))];
 const phaseData=(phase:Phase):PhaseData=>{const fp=row.profile.fingerprints.find(f=>f.phase===phase);if(!fp)throw new Error('Catalog unavailable');return {total:fp.phase_review_count,families:Object.fromEntries(FAMILIES.map(f=>[f,fp.concept_counts.find(c=>c.concept_id===f)?.count??0])) as Record<Family,number>,notes:[]};};
 const phases={nose:phaseData('nose'),palate:phaseData('palate'),finish:phaseData('finish')};
 return {id:row.expression_id,name:row.display_name,meta:[...producers,age].filter((x):x is string=>!!x),tastingCount:row.review_count,pooledRating:poolRatings(row.profile.ratings),phases};
}
async function browse(client:PoolClient,input:CatalogInput,hash:string):Promise<{rows:LightRow[];restarted:boolean}> {
 const c=decodeCatalogCursor(input.after,hash,input);
 const later=input.sort==='a-z'?`(name_key COLLATE "C",expression_id COLLATE "C") > ($5::text COLLATE "C",$6::text COLLATE "C")`:`(review_count < $4 OR (review_count=$4 AND (name_key COLLATE "C",expression_id COLLATE "C") > ($5::text COLLATE "C",$6::text COLLATE "C")))`;
 const order=input.sort==='a-z'?'name_key COLLATE "C",expression_id COLLATE "C"':'review_count DESC,name_key COLLATE "C",expression_id COLLATE "C"';
 // Family-only extraction stays in PG; no full profile/card is transferred in this scan.
 const records=(await client.query(`WITH candidates AS MATERIALIZED (
  SELECT expression_id,name_key,review_count FROM catalog_expression e
  WHERE CASE WHEN $1::text='' THEN true ELSE (
   SELECT c->>'concept_id' FROM jsonb_array_elements(e.profile->'fingerprints') fp
   CROSS JOIN LATERAL jsonb_array_elements(fp->'concept_counts') c
   WHERE fp->>'phase'='nose' AND c->>'concept_id'=ANY($2::text[]) AND (c->>'count')::integer>0
   ORDER BY (c->>'count')::integer DESC,array_position($2::text[],c->>'concept_id') LIMIT 1)=$1 END
 ), anchor AS (SELECT EXISTS(SELECT 1 FROM candidates WHERE expression_id=$6 AND review_count=$4 AND name_key=$5) AS valid)
 SELECT page.*,anchor.valid AS cursor_valid FROM anchor LEFT JOIN LATERAL (
  SELECT expression_id,name_key,review_count FROM candidates
  WHERE NOT $3::boolean OR NOT anchor.valid OR ${later}
  ORDER BY ${order} LIMIT 21
 ) page ON true ORDER BY ${order}`,[input.family,[...FAMILIES],!!c,c?.n??0,c?.key??'',c?.id??''])).rows as (LightRow & {cursor_valid:boolean})[];
 // The left join preserves reset metadata even when the selected family is empty.
 return {rows:records.filter(r=>r.expression_id!==null),restarted:!!input.after&&(!c||!records[0]?.cursor_valid)};
}
async function search(client:PoolClient,input:CatalogInput):Promise<{rows:LightRow[];closeNames:boolean}> {
 const q=nameKey(input.q),tokens=q.split(/\s+/).filter(Boolean);
 if(!q || q.length>256 || tokens.length>8 || tokens.some(t=>t.length>64))return {rows:[],closeNames:false};
 // strpos treats %, _ and backslash literally; all input is parameterized.
 const rows=(await client.query(`SELECT expression_id,name_key,review_count,
 CASE WHEN e.name_key=$1 THEN 0 WHEN strpos(e.name_key,$1)=1 THEN 1
 WHEN NOT EXISTS(SELECT 1 FROM unnest($2::text[]) t WHERE strpos(e.name_key,t)=0) THEN 2 ELSE 3 END AS rank
 FROM catalog_expression e WHERE NOT EXISTS(SELECT 1 FROM unnest($2::text[]) t WHERE
 strpos(e.name_key,t)=0 AND strpos(lower(normalize(e.producer_summary,NFKC)),t)=0
 AND NOT EXISTS(SELECT 1 FROM catalog_alias a WHERE a.expression_id=e.expression_id AND strpos(a.alias_key,t)>0))
 ORDER BY rank,review_count DESC,name_key COLLATE "C",expression_id COLLATE "C" LIMIT 26`,[q,tokens])).rows as LightRow[];
 if(rows.length)return {rows,closeNames:false};
 // No cache: the lightweight name list comes from this request's catalog snapshot.
 const names=(await client.query('SELECT expression_id,name_key,review_count FROM catalog_expression ORDER BY name_key COLLATE "C",expression_id COLLATE "C" LIMIT 2001')).rows as LightRow[];
 if(names.length>FUZZY_NAME_LIMIT)throw new Error('Catalog unavailable');
 const matches=names.map(row=>({row,distance:closeNameDistance(tokens,row.name_key)})).filter(x=>x.distance!==null);
 matches.sort((a,b)=>a.distance!-b.distance! || b.row.review_count-a.row.review_count || Buffer.compare(Buffer.from(a.row.name_key),Buffer.from(b.row.name_key)) || Buffer.compare(Buffer.from(a.row.expression_id),Buffer.from(b.row.expression_id)));
 return {rows:matches.slice(0,26).map(x=>x.row),closeNames:matches.length>0};
}
export async function readCatalog(pool:Pool,input:CatalogInput):Promise<CatalogResult> {
 let client:PoolClient|undefined,failed=true;
 try{
  client=await pool.connect();await client.query('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY');await client.query("SET LOCAL statement_timeout = '2000ms'");
  const meta=(await client.query('SELECT bundle_hash,catalog_schema_version FROM catalog_meta WHERE singleton=true')).rows[0];
  if(!meta){await client.query('COMMIT');failed=false;return {state:'not_loaded'};}
  if(meta.catalog_schema_version!==CATALOG_SCHEMA_VERSION)throw new Error('Catalog unavailable');
  const found=input.mode==='search'?{...(await search(client,input)),restarted:false}:{...(await browse(client,input,meta.bundle_hash)),closeNames:false};
  const limit=input.mode==='search'?SEARCH_LIMIT:CATALOG_PAGE_SIZE,selected=found.rows.slice(0,limit);let rows:CatalogCard[]=[];
  if(selected.length){
   const profiles=(await client.query('SELECT expression_id,display_name,name_key,review_count,card,profile FROM catalog_expression WHERE expression_id=ANY($1::text[])',[selected.map(x=>x.expression_id)])).rows as ProfileRow[];
   const map=new Map(profiles.map(x=>[x.expression_id,x]));rows=selected.map(x=>{const row=map.get(x.expression_id);if(!row)throw new Error('Catalog unavailable');return catalogCard(row);});
  }
  await client.query('COMMIT');failed=false;
  return {state:'ready',rows,capped:input.mode==='search'&&found.rows.length>limit,closeNames:found.closeNames,restarted:found.restarted,nextCursor:input.mode==='discover'&&found.rows.length>limit?encodeCatalogCursor(selected[selected.length-1],meta.bundle_hash,input):null};
 }catch{return {state:'error'};}finally{client?.release(failed);}
}
