import {CATALOG_SCHEMA_VERSION} from './catalog-version.ts';
import {catalogCard} from './catalog-reader.ts';
import {randomUUID} from 'node:crypto';
import type {Pool,PoolClient} from 'pg';
import {emptyPrint,conceptFamilies,type MentionSnapshot} from './member-print.ts';
import {PHASES,type Concept} from './whisky-data.ts';
import {validateTasting,blankPicks,type TastingInput,type OwnTasting,type SavedTasting,type TastingContext,type TastingResult,type TastingErrorCode} from './tasting-contract.ts';
class TastingFault extends Error {constructor(readonly code:TastingErrorCode){super(code);}}
export const fail=(code:TastingErrorCode):never=>{throw new TastingFault(code);};
function safeId(id:string){if(!id||id.length>256)fail('EXPRESSION_NOT_FOUND');}
export async function transaction<T>(pool:Pool,write:boolean,run:(c:PoolClient)=>Promise<T>):Promise<TastingResult<T>>{
 let client:PoolClient|undefined,failed=true;
 try{client=await pool.connect();await client.query(write?'BEGIN':'BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY');await client.query("SET LOCAL statement_timeout='2000ms'");
  if(write)await client.query('SELECT pg_advisory_xact_lock(74821362)'); // Serializes with catalog replacement and concurrent upserts.
  const value=await run(client);await client.query('COMMIT');failed=false;return {ok:true,value};
 }catch(error){if(client)try{await client.query('ROLLBACK');failed=false;}catch{}return {ok:false,error:error instanceof TastingFault?error.code:'UNAVAILABLE'};}
 finally{client?.release(failed);}
}
export async function canonical(c:PoolClient,id:string,kind:'expression'|'release'){
 safeId(id);
 const row=(await c.query(`WITH RECURSIVE chain AS (
 SELECT $1::text AS id,ARRAY[$1::text] AS path,false AS cycle,0 AS depth
 UNION ALL SELECT r.target_id,chain.path||r.target_id,r.target_id=ANY(chain.path),chain.depth+1
 FROM chain JOIN catalog_redirect r ON r.kind=$2 AND r.source_id=chain.id WHERE NOT chain.cycle AND chain.depth<64
 ) SELECT id,cycle,depth FROM chain ORDER BY depth DESC LIMIT 1`,[id,kind])).rows[0];
 if(row.cycle||row.depth===64)fail('CATALOG_CONFLICT');return row.id as string;
}
async function existing(c:PoolClient,member:string,id:string):Promise<OwnTasting|null>{
 const rows=(await c.query(`WITH RECURSIVE aliases AS (
 SELECT $1::text AS id,ARRAY[$1::text] AS path,0 AS depth
 UNION ALL SELECT r.source_id,a.path||r.source_id,a.depth+1 FROM aliases a
 JOIN catalog_redirect r ON r.kind='expression' AND r.target_id=a.id WHERE a.depth<64 AND NOT r.source_id=ANY(a.path)
 ) SELECT t.* FROM tasting t WHERE member_google_id=$2 AND expression_id IN(SELECT id FROM aliases)
 ORDER BY updated_at DESC,id COLLATE "C" LIMIT 2`,[id,member])).rows;
 if(rows.length>1)fail('CATALOG_CONFLICT');const r=rows[0];if(!r)return null;
 const picks=blankPicks();for(const p of (await c.query('SELECT phase,concept_id FROM tasting_pick WHERE tasting_id=$1 ORDER BY phase,concept_id COLLATE "C"',[r.id])).rows)picks[p.phase as keyof typeof picks].push(p.concept_id);
 const meta=(await c.query('SELECT ontology_version FROM catalog_meta WHERE singleton=true')).rows[0];
 return {id:r.id,expressionId:id,releaseId:r.release_id?await canonical(c,r.release_id,'release'):null,rating:Number(r.rating),picks,words:JSON.parse(r.note),notes:r.notes??'',ontologyVersion:meta.ontology_version,createdAt:r.created_at.toISOString(),updatedAt:r.updated_at.toISOString()};
}
export async function readTastingContext(pool:Pool,member:string,id:string):Promise<TastingResult<TastingContext>>{
 return transaction(pool,false,async c=>{
  const resolved=await canonical(c,id,'expression');
  const row=(await c.query('SELECT display_name FROM catalog_expression WHERE expression_id=$1',[resolved])).rows[0];if(!row)fail('EXPRESSION_NOT_FOUND');
  const meta=(await c.query('SELECT catalog_schema_version,ontology_version,ontology FROM catalog_meta WHERE singleton=true')).rows[0];if(!meta||meta.catalog_schema_version!==CATALOG_SCHEMA_VERSION)fail('UNAVAILABLE');
  const releases=(await c.query('SELECT release_id,batch,vintage_year,bottling_year,abv FROM catalog_release WHERE expression_id=$1 ORDER BY release_id COLLATE "C" LIMIT 101',[resolved])).rows;
  if(releases.length>100)fail('UNAVAILABLE');
  return {expressionId:resolved,name:row.display_name,memberKey:member,ontologyVersion:meta.ontology_version,concepts:meta.ontology.concepts as Concept[],
   releases:releases.map(r=>({id:r.release_id,label:[r.batch&&`Batch ${r.batch}`,r.vintage_year&&`Vintage ${r.vintage_year}`,r.bottling_year&&`Bottled ${r.bottling_year}`,r.abv&&`${r.abv}% ABV`].filter(Boolean).join(' · ')||'Release'})),own:await existing(c,member,resolved)};
 });
}
// Aggregate only this member; no catalog-review fingerprints, ratings, notes or identities leave this query.
export async function ownPrint(c:PoolClient,member:string,concepts:Concept[]):Promise<MentionSnapshot>{
 const snapshot=emptyPrint();snapshot.total=Number((await c.query('SELECT count(*) AS n FROM tasting WHERE member_google_id=$1',[member])).rows[0].n);
 const vocabulary=JSON.stringify([...conceptFamilies(concepts)].map(([id,family])=>({id,family})));
 const rows=(await c.query(`SELECT p.phase,v.family,count(DISTINCT t.id) AS n FROM tasting t
 JOIN tasting_pick p ON p.tasting_id=t.id
 JOIN jsonb_to_recordset($2::jsonb) AS v(id text,family text) ON v.id=p.concept_id
 WHERE t.member_google_id=$1 GROUP BY p.phase,v.family`,[member,vocabulary])).rows;
 for(const row of rows)snapshot.counts[row.phase as keyof typeof snapshot.counts][row.family as keyof typeof snapshot.counts.nose]=Number(row.n);
 return snapshot;
}
export async function saveTasting(pool:Pool,member:string,input:unknown):Promise<TastingResult<SavedTasting>>{
 const parsed=validateTasting(input);if(!parsed.ok)return parsed;
 return transaction(pool,true,async c=>{
  const data=parsed.value,expressionId=await canonical(c,data.expressionId,'expression');
  if(!(await c.query('SELECT 1 FROM catalog_expression WHERE expression_id=$1',[expressionId])).rowCount)fail('EXPRESSION_NOT_FOUND');
  const meta=(await c.query('SELECT catalog_schema_version,ontology_version,ontology FROM catalog_meta WHERE singleton=true')).rows[0];
  if(!meta||meta.catalog_schema_version!==CATALOG_SCHEMA_VERSION)fail('UNAVAILABLE');
  if(meta.ontology_version!==data.ontologyVersion)fail('CATALOG_CHANGED');
  const known=new Set<string>(meta.ontology.concepts.map((x:Concept)=>x.concept_id));
  if(PHASES.some(p=>data.picks[p].some(id=>!known.has(id))))fail('UNKNOWN_CONCEPT');
  let releaseId:string|null=null;
  if(data.releaseId){releaseId=await canonical(c,data.releaseId,'release');if(!(await c.query('SELECT 1 FROM catalog_release WHERE release_id=$1 AND expression_id=$2',[releaseId,expressionId])).rowCount)fail('RELEASE_MISMATCH');}
  const old=await existing(c,member,expressionId),before=await ownPrint(c,member,meta.ontology.concepts);
  // Follow an imported redirect on edit without replacing the tasting's identity/history.
  if(old)await c.query('UPDATE tasting SET expression_id=$1 WHERE id=$2 AND member_google_id=$3',[expressionId,old.id,member]);
  const row=(await c.query(`INSERT INTO tasting(id,member_google_id,expression_id,release_id,rating,note,notes) VALUES($1,$2,$3,$4,$5,$6,$7)
   ON CONFLICT(member_google_id,expression_id) DO UPDATE SET release_id=EXCLUDED.release_id,rating=EXCLUDED.rating,note=EXCLUDED.note,notes=EXCLUDED.notes,updated_at=clock_timestamp() RETURNING *`,[old?.id??randomUUID(),member,expressionId,releaseId,data.rating,JSON.stringify(data.words),data.notes])).rows[0];
  await c.query('DELETE FROM tasting_pick WHERE tasting_id=$1',[row.id]);
  for(const phase of PHASES)for(const id of [...data.picks[phase]].sort())await c.query('INSERT INTO tasting_pick VALUES($1,$2,$3)',[row.id,phase,id]);
  // Any successful tasting save fulfils this member's wishlist entry, including historical aliases.
  await c.query(`WITH RECURSIVE aliases AS (
   SELECT $1::text AS id,ARRAY[$1::text] AS path
   UNION ALL SELECT r.source_id,a.path||r.source_id FROM aliases a JOIN catalog_redirect r ON r.kind='expression' AND r.target_id=a.id WHERE cardinality(a.path)<65 AND NOT r.source_id=ANY(a.path)
  ) DELETE FROM wishlist WHERE member_google_id=$2 AND expression_id IN(SELECT id FROM aliases)`,[expressionId,member]);
  const after=await ownPrint(c,member,meta.ontology.concepts);
  return {...data,reveal:{before,after},id:row.id,expressionId,releaseId,createdAt:row.created_at.toISOString(),updatedAt:row.updated_at.toISOString()};
 });
}
export async function deleteTasting(pool:Pool,member:string,id:string):Promise<TastingResult<null>>{
 return transaction(pool,true,async c=>{const resolved=await canonical(c,id,'expression'),own=await existing(c,member,resolved);if(own)await c.query('DELETE FROM tasting WHERE id=$1 AND member_google_id=$2',[own.id,member]);return null;});
}
export async function recentTastingChoices(pool:Pool,member:string){
 return transaction(pool,false,async c=>(await c.query(`WITH RECURSIVE recent AS (
 SELECT expression_id,updated_at FROM tasting WHERE member_google_id=$1 ORDER BY updated_at DESC,id COLLATE "C" LIMIT 10
 ), chain AS (
 SELECT expression_id AS id,updated_at,ARRAY[expression_id] AS path,0 AS depth FROM recent
 UNION ALL SELECT r.target_id,c.updated_at,c.path||r.target_id,c.depth+1 FROM chain c
 JOIN catalog_redirect r ON r.kind='expression' AND r.source_id=c.id WHERE c.depth<64 AND NOT r.target_id=ANY(c.path)
 ) SELECT e.expression_id,e.display_name,e.review_count,e.name_key,e.card,e.profile FROM chain c
 JOIN catalog_expression e ON e.expression_id=c.id WHERE NOT EXISTS(SELECT 1 FROM catalog_redirect r WHERE r.kind='expression' AND r.source_id=c.id)
 GROUP BY e.expression_id ORDER BY max(c.updated_at) DESC,e.expression_id COLLATE "C" LIMIT 10`,[member])).rows.map(row=>{const card=catalogCard(row);return {id:card.id,name:card.name,tastingCount:card.tastingCount,phases:card.phases};}));
}
