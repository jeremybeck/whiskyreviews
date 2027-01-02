import type {Pool,PoolClient} from 'pg';
import {transaction,canonical,fail} from './tasting-store.ts';
import {CATALOG_SCHEMA_VERSION} from './catalog-version.ts';
import {catalogCard} from './catalog-reader.ts';
import {blankPicks,choiceLabel,type TastingResult,type OwnTasting} from './tasting-contract.ts';
import {SHELF_PAGE_SIZE,shelfCursor,validateShelfWrite,type ShelfFlags,type ShelfTab,type ShelfPage} from './shelf-contract.ts';
import type {Concept,Phase} from './whisky-data.ts';
const aliases=`WITH RECURSIVE aliases AS (
 SELECT $1::text AS id,ARRAY[$1::text] AS path
 UNION ALL SELECT r.source_id,a.path||r.source_id FROM aliases a JOIN catalog_redirect r ON r.kind='expression' AND r.target_id=a.id
 WHERE cardinality(a.path)<65 AND NOT r.source_id=ANY(a.path)
)`;
async function live(c:PoolClient,id:string){const resolved=await canonical(c,id,'expression');if(!(await c.query('SELECT 1 FROM catalog_expression WHERE expression_id=$1',[resolved])).rowCount)fail('EXPRESSION_NOT_FOUND');return resolved;}
async function flags(c:PoolClient,member:string,id:string):Promise<ShelfFlags>{
 const row=(await c.query(aliases+` SELECT EXISTS(SELECT 1 FROM favorite WHERE member_google_id=$2 AND expression_id IN(SELECT id FROM aliases)) AS favorite,
 EXISTS(SELECT 1 FROM wishlist WHERE member_google_id=$2 AND expression_id IN(SELECT id FROM aliases)) AS wishlist`,[id,member])).rows[0];return {expressionId:id,favorite:row.favorite,wishlist:row.wishlist};
}
export const readShelfFlags=(pool:Pool,member:string,id:string)=>transaction(pool,false,async c=>flags(c,member,await live(c,id)));
export async function writeShelf(pool:Pool,member:string,input:unknown):Promise<TastingResult<ShelfFlags>>{
 const parsed=validateShelfWrite(input);if(!parsed.ok)return parsed;
 return transaction(pool,true,async c=>{
  const data=parsed.value,id=await live(c,data.expressionId),table=data.list; // Strict enum, never source text.
  const meta=(await c.query('SELECT catalog_schema_version FROM catalog_meta WHERE singleton=true')).rows[0];if(meta?.catalog_schema_version!==CATALOG_SCHEMA_VERSION)fail('UNAVAILABLE');
  const previous=(await c.query(aliases+` SELECT to_char(min(created_at) AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"') AS time FROM ${table} WHERE member_google_id=$2 AND expression_id IN(SELECT id FROM aliases)`,[id,member])).rows[0].time;
  await c.query(aliases+` DELETE FROM ${table} WHERE member_google_id=$2 AND expression_id IN(SELECT id FROM aliases)`,[id,member]);
  if(data.saved)await c.query(`INSERT INTO ${table}(member_google_id,expression_id,created_at) VALUES($1,$2,COALESCE($3::timestamptz,clock_timestamp()))`,[member,id,previous]);
  return flags(c,member,id);
 });
}
export async function readShelf(pool:Pool,member:string,tab:ShelfTab,after=''):Promise<TastingResult<ShelfPage>>{
 if(!['favorites','wishlist','diary'].includes(tab))return {ok:false,error:'INVALID_INPUT'};
 let cursor:ReturnType<typeof shelfCursor>;try{cursor=shelfCursor(after);}catch{return {ok:false,error:'INVALID_INPUT'};}
 return transaction(pool,false,async c=>{
  const meta=(await c.query('SELECT catalog_schema_version,ontology_version,ontology FROM catalog_meta WHERE singleton=true')).rows[0];if(meta?.catalog_schema_version!==CATALOG_SCHEMA_VERSION)fail('UNAVAILABLE');
  const table=tab==='favorites'?'favorite':tab==='wishlist'?'wishlist':'tasting';
  const rows=(await c.query(`WITH RECURSIVE chain AS (
   SELECT expression_id AS source_id,expression_id AS id,created_at AS time,ARRAY[expression_id] AS path,false AS cycle,0 AS depth FROM ${table} WHERE member_google_id=$1
   UNION ALL SELECT c.source_id,r.target_id,c.time,c.path||r.target_id,r.target_id=ANY(c.path),c.depth+1 FROM chain c
   JOIN catalog_redirect r ON r.kind='expression' AND r.source_id=c.id WHERE NOT c.cycle AND c.depth<64
  ), terminal AS (SELECT * FROM chain c WHERE c.cycle OR c.depth=64 OR NOT EXISTS(SELECT 1 FROM catalog_redirect r WHERE r.kind='expression' AND r.source_id=c.id)),
  chosen AS (SELECT DISTINCT ON(id) *,count(*) OVER(PARTITION BY id) AS copies FROM terminal ORDER BY id,time DESC,source_id COLLATE "C" DESC)
  SELECT c.*,to_char(c.time AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"') AS cursor_time,e.expression_id,e.display_name,e.review_count,e.card,e.profile FROM chosen c LEFT JOIN catalog_expression e ON e.expression_id=c.id
  WHERE ($2::timestamptz IS NULL OR (c.time,c.id COLLATE "C")<($2::timestamptz,$3::text COLLATE "C"))
  ORDER BY c.time DESC,c.id COLLATE "C" DESC LIMIT $4`,[member,cursor?.time??null,cursor?.id??'',SHELF_PAGE_SIZE+1])).rows;
  if(rows.some(r=>r.cycle||r.depth===64||!r.expression_id||tab==='diary'&&Number(r.copies)>1))fail('CATALOG_CONFLICT');
  const page=rows.slice(0,SHELF_PAGE_SIZE),own=new Map<string,OwnTasting>();
  if(tab==='diary'&&page.length){
   const ts=(await c.query('SELECT * FROM tasting WHERE member_google_id=$1 AND expression_id=ANY($2::text[])',[member,page.map(r=>r.source_id)])).rows;
   const picks=(await c.query('SELECT tasting_id,phase,concept_id FROM tasting_pick WHERE tasting_id=ANY($1::text[]) ORDER BY phase,concept_id COLLATE "C"',[ts.map(r=>r.id)])).rows;
   for(const t of ts){const selected=blankPicks();for(const p of picks)if(p.tasting_id===t.id)selected[p.phase as Phase].push(p.concept_id);
    own.set(t.expression_id,{id:t.id,expressionId:t.expression_id,releaseId:t.release_id,rating:Number(t.rating),picks:selected,words:JSON.parse(t.note),notes:t.notes??'',ontologyVersion:meta.ontology_version,createdAt:t.created_at.toISOString(),updatedAt:t.updated_at.toISOString()});}
  }
  const last=page.at(-1);
  return {rows:page.map(r=>{const card=catalogCard(r),t=own.get(r.source_id);return {id:card.id,name:card.name,meta:card.meta,tastingCount:card.tastingCount,phases:card.phases,...(t?{own:{...t,expressionId:card.id}}:{})};}),
   next:rows.length>SHELF_PAGE_SIZE&&last?Buffer.from(JSON.stringify({time:last.cursor_time,id:last.id})).toString('base64url'):null,
   labels:Object.fromEntries((meta.ontology.concepts as Concept[]).map(c=>[c.concept_id,choiceLabel(c)]))};
 });
}
