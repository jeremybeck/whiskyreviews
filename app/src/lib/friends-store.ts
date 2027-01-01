import type {Pool} from 'pg';
import {canonical,transaction,fail} from './tasting-store.ts';
import {CATALOG_SCHEMA_VERSION} from './catalog-version.ts';
import {shelfCursor} from './shelf-contract.ts';
import {FRIEND_PAGE_SIZE,safeFriendName,friendInitials,sharedWords,phaseMap,phaseFromCounts,friendPhases,conceptClosure,ratingTenths,type FriendTasting,type FriendsData} from './friends.ts';
import type {Concept,Phase} from './whisky-data.ts';
const visible=`WITH RECURSIVE aliases AS (
 SELECT $1::text AS id,ARRAY[$1::text] AS path
 UNION ALL SELECT r.source_id,a.path||r.source_id FROM aliases a JOIN catalog_redirect r ON r.kind='expression' AND r.target_id=a.id WHERE cardinality(a.path)<65 AND NOT r.source_id=ANY(a.path)
), latest AS (
 SELECT DISTINCT ON(t.member_google_id) t.id,t.rating,t.created_at,t.updated_at,u.display_name
 FROM tasting t JOIN app_user u ON u.google_id=t.member_google_id JOIN allowlist a ON a.email=u.email
 WHERE t.member_google_id<>$2 AND t.expression_id IN(SELECT id FROM aliases)
 ORDER BY t.member_google_id,t.updated_at DESC,t.id COLLATE "C"
) `;
export async function readFriends(pool:Pool,member:string,id:string,after=''){
 let cursor:ReturnType<typeof shelfCursor>;try{cursor=shelfCursor(after);}catch{return {ok:false,error:'INVALID_INPUT'} as const;}
 return transaction(pool,false,async c=>{
  if(!(await c.query('SELECT 1 FROM app_user u JOIN allowlist a ON a.email=u.email WHERE google_id=$1',[member])).rowCount)fail('UNAUTHENTICATED');
  const resolved=await canonical(c,id,'expression');
  if(!(await c.query('SELECT 1 FROM catalog_expression WHERE expression_id=$1',[resolved])).rowCount)fail('EXPRESSION_NOT_FOUND');
  const meta=(await c.query('SELECT catalog_schema_version,ontology FROM catalog_meta WHERE singleton=true')).rows[0];if(meta?.catalog_schema_version!==CATALOG_SCHEMA_VERSION)fail('UNAVAILABLE');
  const concepts=meta.ontology.concepts as Concept[],params=[resolved,member];
  const totals=(await c.query(visible+`SELECT count(*)::int AS total,COALESCE(sum(rating*2),0)::bigint AS half,
   count(*) FILTER(WHERE EXISTS(SELECT 1 FROM tasting_pick p WHERE p.tasting_id=latest.id AND p.phase='nose'))::int AS nose,
   count(*) FILTER(WHERE EXISTS(SELECT 1 FROM tasting_pick p WHERE p.tasting_id=latest.id AND p.phase='palate'))::int AS palate,
   count(*) FILTER(WHERE EXISTS(SELECT 1 FROM tasting_pick p WHERE p.tasting_id=latest.id AND p.phase='finish'))::int AS finish FROM latest`,params)).rows[0];
  const total=Number(totals.total),half=Number(totals.half);
  const counts=(await c.query(visible+`SELECT p.phase,v.ancestor AS id,count(DISTINCT l.id)::int AS n,count(DISTINCT l.id) FILTER(WHERE p.concept_id=v.ancestor)::int AS direct
   FROM latest l JOIN tasting_pick p ON p.tasting_id=l.id JOIN jsonb_to_recordset($3::jsonb) v(id text,ancestor text) ON v.id=p.concept_id GROUP BY p.phase,v.ancestor`,[...params,JSON.stringify(conceptClosure(concepts))])).rows;
  const source=(await c.query(visible+`SELECT l.*,t.note,to_char(l.updated_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"') AS cursor_time FROM latest l JOIN tasting t ON t.id=l.id
   WHERE ($3::timestamptz IS NULL OR l.updated_at<$3::timestamptz OR (l.updated_at=$3::timestamptz AND l.id COLLATE "C">$4 COLLATE "C"))
   ORDER BY l.updated_at DESC,l.id COLLATE "C" LIMIT 11`,[...params,cursor?.time??null,cursor?.id??''])).rows;
  const allPicks=(await c.query('SELECT tasting_id,phase,concept_id FROM tasting_pick WHERE tasting_id=ANY($1::text[]) ORDER BY tasting_id,phase,concept_id COLLATE \"C\"',[source.slice(0,FRIEND_PAGE_SIZE).map(r=>r.id)])).rows;
  const rows:FriendTasting[]=[];
  for(const row of source.slice(0,FRIEND_PAGE_SIZE)){
   const name=safeFriendName(row.display_name),words=JSON.parse(row.note),picks=phaseMap(()=>[] as string[]);
   for(const pick of allPicks.filter(p=>p.tasting_id===row.id))picks[pick.phase as Phase].push(pick.concept_id);
   rows.push({id:row.id,name,initials:friendInitials(name),rating:Number(row.rating),picks,words:phaseMap(p=>sharedWords(words[p])),createdAt:row.created_at.toISOString()});
  }
  const last=source.slice(0,FRIEND_PAGE_SIZE).at(-1);
  const value:FriendsData={total,ratingTenths:ratingTenths(half,total),rows,phases:phaseMap(p=>phaseFromCounts(Number(totals[p]),concepts,counts.filter(r=>r.phase===p))),pagePhases:friendPhases(rows,concepts),labels:Object.fromEntries(concepts.map(c=>[c.concept_id,c.label])),next:source.length>FRIEND_PAGE_SIZE&&last?Buffer.from(JSON.stringify({time:last.cursor_time,id:last.id})).toString('base64url'):null};
  return value;
 });
}
