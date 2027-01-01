import type {Pool} from 'pg';
import {transaction,fail} from './tasting-store.ts';
import {conceptFamilies} from './member-print.ts';
import {emptyComparison,COMPARISON_PHASE,type ComparisonCounts} from './bottle-comparison.ts';
import type {Concept,Family} from './whisky-data.ts';

// One aggregate query, at most eight counts; transaction gives a 2s statement
// bound. No tasting text, rating, email or another member's rows are projected.
export async function readComparison(pool:Pool,member:string,concepts:Concept[]){
 return transaction(pool,false,async c=>{
  const vocabulary=JSON.stringify([...conceptFamilies(concepts)].map(([id,family])=>({id,family})));
  const row=(await c.query(`WITH viewer AS (
   SELECT u.google_id FROM app_user u JOIN allowlist a ON a.email=u.email WHERE u.google_id=$1
  ), described AS (
   SELECT t.id,p.concept_id FROM tasting t JOIN viewer v ON v.google_id=t.member_google_id
   JOIN tasting_pick p ON p.tasting_id=t.id AND p.phase=$3
  ), counts AS (
   SELECT v.family,count(DISTINCT n.id)::int AS n FROM described n
   JOIN jsonb_to_recordset($2::jsonb) v(id text,family text) ON v.id=n.concept_id GROUP BY v.family
  ) SELECT EXISTS(SELECT 1 FROM viewer) AS allowed,
   (SELECT count(DISTINCT id)::int FROM described) AS total,
   COALESCE((SELECT jsonb_object_agg(family,n) FROM counts),'{}'::jsonb) AS counts`,[member,vocabulary,COMPARISON_PHASE])).rows[0];
  if(!row.allowed)fail('UNAUTHENTICATED');
  const result:ComparisonCounts=emptyComparison();result.total=row.total;
  for(const [family,n] of Object.entries(row.counts))result.counts[family as Family]=Number(n);
  return result;
 });
}
