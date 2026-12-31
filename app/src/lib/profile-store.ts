import type {Pool} from 'pg';
import {transaction,canonical,fail} from './tasting-store.ts';
import {readSimilarityIndex} from './whisky-similarity-reader.ts';
import {CATALOG_SCHEMA_VERSION} from './catalog-version.ts';
import {validateFirstOpen} from './profile-contract.ts';
import {updateMemberName} from './store.ts';
import {startingPool,personalRecommendations,seedBottle,type PersonalTasting} from './personal-scorer.ts';
import type {Concept} from './whisky-data.ts';
export async function isOnboarded(pool:Pool,member:string):Promise<boolean>{
 const row=(await pool.query('SELECT onboarded_at FROM app_user WHERE google_id=$1',[member])).rows[0];return !!row?.onboarded_at;
}
export async function readPersonal(pool:Pool,member:string){return transaction(pool,false,async c=>{
 const meta=(await c.query('SELECT bundle_hash,catalog_schema_version,ontology FROM catalog_meta WHERE singleton=true')).rows[0];if(meta?.catalog_schema_version!==CATALOG_SCHEMA_VERSION)fail('UNAVAILABLE');
 const index=await readSimilarityIndex(pool,c,meta.bundle_hash),redirects=new Map<string,string>((await c.query("SELECT source_id,target_id FROM catalog_redirect WHERE kind='expression'")).rows.map(r=>[r.source_id,r.target_id]));
 const picks=(await c.query('SELECT expression_id FROM member_pick WHERE member_google_id=$1 ORDER BY position',[member])).rows.map(r=>r.expression_id as string);
 const excluded=(await c.query(`SELECT expression_id FROM favorite WHERE member_google_id=$1 UNION SELECT expression_id FROM wishlist WHERE member_google_id=$1 LIMIT 5001`,[member])).rows.map(r=>r.expression_id as string);
 const rows=(await c.query(`SELECT t.expression_id,t.rating,jsonb_build_object(
  'nose',(SELECT COALESCE(jsonb_agg(concept_id ORDER BY concept_id),'[]'::jsonb) FROM tasting_pick WHERE tasting_id=t.id AND phase='nose'),
  'palate',(SELECT COALESCE(jsonb_agg(concept_id ORDER BY concept_id),'[]'::jsonb) FROM tasting_pick WHERE tasting_id=t.id AND phase='palate'),
  'finish',(SELECT COALESCE(jsonb_agg(concept_id ORDER BY concept_id),'[]'::jsonb) FROM tasting_pick WHERE tasting_id=t.id AND phase='finish')) AS picks
  FROM tasting t WHERE member_google_id=$1 ORDER BY t.id COLLATE "C" LIMIT 5001`,[member])).rows;
 if(rows.length>5000||excluded.length>5000)fail('UNAVAILABLE');
 const tastings:PersonalTasting[]=rows.map(r=>({expressionId:r.expression_id,rating:Number(r.rating),picks:r.picks}));
 const input={tastings,picks,excluded,redirects,concepts:meta.ontology.concepts as Concept[]},page=personalRecommendations(input,index);
 const resolved=[];for(const id of picks){const target=await canonical(c,id,'expression'),b=index.bottles.find(b=>b.id===target);if(b)resolved.push(b);}
 return {page,preview:seedBottle(resolved),pool:startingPool(index),picks:resolved.map(b=>b.id)};
});}
export async function writeFirstOpen(pool:Pool,member:string,input:unknown){
 const parsed=validateFirstOpen(input);if(!parsed.ok)return parsed;
 return transaction(pool,true,async c=>{
  const selected:string[]=[];for(const id of parsed.value.picks){const target=await canonical(c,id,'expression'),row=(await c.query('SELECT review_count FROM catalog_expression WHERE expression_id=$1',[target])).rows[0];if(!row||row.review_count<5)fail('INVALID_INPUT');selected.push(target);}
  if(new Set(selected).size!==selected.length)fail('INVALID_INPUT');
  // Same validated-name SQL primitive as Me, within the onboarding transaction.
  if(parsed.value.displayName&&!await updateMemberName(c,member,parsed.value.displayName))fail('UNAUTHENTICATED');
  const row=await c.query('UPDATE app_user SET onboarded_at=COALESCE(onboarded_at,clock_timestamp()) WHERE google_id=$1',[member]);if(!row.rowCount)fail('UNAUTHENTICATED');
  if(parsed.value.skip)return null;
  await c.query('DELETE FROM member_pick WHERE member_google_id=$1',[member]);
  for(let i=0;i<selected.length;i++)await c.query('INSERT INTO member_pick(member_google_id,expression_id,position) VALUES($1,$2,$3)',[member,selected[i],i+1]);
  return null;
 });
}
