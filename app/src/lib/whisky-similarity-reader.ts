import type { Pool, PoolClient } from 'pg';
import { FAMILIES, PHASES, type ExpressionRow, type Family, type Phase, type PhaseData } from './whisky-data.ts';
import { buildSimilarityIndex, type SimilarityIndex, type SimilarityBottle } from './whisky-similarity.ts';
export const SIMILARITY_CATALOG_LIMIT = 2000;
// One bounded entry per pool, replaced on bundle change. Concurrent misses share a query.
export function createSimilarityCache() {
  const entries = new WeakMap<Pool,{hash:string;value:Promise<SimilarityIndex>}>();
  return async (pool:Pool,client:PoolClient,hash:string):Promise<SimilarityIndex> => {
    const cached=entries.get(pool);if(cached?.hash===hash)return cached.value;
    const value=(async()=>{
      // Only 24 family counts and known card metadata cross the wire. No notes/reviews/ratings.
      const rows=(await client.query(`SELECT e.expression_id,e.display_name,e.name_key,e.review_count,
        jsonb_build_object('age_status',e.age_status,'age_years',e.age_years,'producers',e.card->'producers') AS card,
        jsonb_build_object('ratings','[]'::jsonb,'fingerprints',(
          SELECT jsonb_agg(jsonb_build_object('phase',fp->>'phase','phase_review_count',fp->'phase_review_count',
            'concept_counts',(SELECT COALESCE(jsonb_agg(c),'[]'::jsonb) FROM jsonb_array_elements(fp->'concept_counts') c
              WHERE c->>'concept_id'=ANY($1::text[]))))
          FROM jsonb_array_elements(e.profile->'fingerprints') fp)) AS profile
        FROM catalog_expression e WHERE NOT EXISTS (
          SELECT 1 FROM catalog_redirect r WHERE r.kind='expression' AND r.source_id=e.expression_id)
        ORDER BY e.expression_id COLLATE "C" LIMIT 2001`,[[...FAMILIES]])).rows;
      if(rows.length>SIMILARITY_CATALOG_LIMIT)throw new Error('Similarity catalog too large');
      return buildSimilarityIndex(rows.map(similarityBottle));
    })();
    const entry={hash,value};entries.set(pool,entry);
    try{return await value;}catch(error){if(entries.get(pool)===entry)entries.delete(pool);throw error;}
  };
}
export const readSimilarityIndex=createSimilarityCache();

function similarityBottle(row:ExpressionRow):SimilarityBottle {
  const phaseData=(phase:Phase):PhaseData=>{
    const fp=row.profile.fingerprints.find(f=>f.phase===phase);if(!fp)throw new Error('Catalog unavailable');
    return {total:fp.phase_review_count,notes:[],families:Object.fromEntries(FAMILIES.map(f=>[f,fp.concept_counts.find(c=>c.concept_id===f)?.count??0])) as Record<Family,number>};
  };
  return {id:row.expression_id,name:row.display_name,tastingCount:row.review_count,
    meta:[...new Set(row.card.producers.map(p=>p.display_name).filter(Boolean)),
      ...(row.card.age_status==='stated' && row.card.age_years!==null?[`${row.card.age_years} years`]:row.card.age_status==='nas'?['No age statement']:[])],
    phases:{nose:phaseData('nose'),palate:phaseData('palate'),finish:phaseData('finish')},
  };
}
