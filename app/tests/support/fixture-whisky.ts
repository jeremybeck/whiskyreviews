import {excerptCases} from './reddit-excerpt-cases.ts';
import {catalogWhisky} from './fixture-catalog.ts';
import {buildSimilarityIndex,similarWhiskies} from '../../src/lib/whisky-similarity.ts';
import { syntheticCatalog } from "./catalog-fixture.ts";
import { projectWhisky, type WhiskyResult, type ExpressionRow, REVIEW_PAGE_SIZE } from "../../src/lib/whisky-data.ts";
export async function fixtureWhisky(id: string, cursor: string): Promise<WhiskyResult> {
  if(/^fixture-catalog-\d{3}$/.test(id)){
    const {catalogWhisky}=await import('./fixture-catalog.ts');const i=Number(id.slice(-3));
    return i<45?{state:'ready',requestedId:id,whisky:withRelated(catalogWhisky(i))}:{state:'not_found'};
  }
  if (id === "fixture-not-loaded") return { state:"not_loaded" };
  if (id === "fixture-error") return { state:"error" };
  if (!["fixture-expression-a","fixture-excerpts","fixture-one-related","fixture-empty","fixture-old-a","fixture-early","fixture-no-ratings","fixture-loading","fixture-ranking","fixture-zero","fixture-one-rating","fixture-unknown-release"].includes(id)) return { state:"not_found" };
  if (id === "fixture-loading") await new Promise((resolve)=>setTimeout(resolve,4000));
  const source=await syntheticCatalog(id==="fixture-empty" ? 0 : id==="fixture-early" ? 3 : 14,id!=="fixture-no-ratings" && id!=="fixture-early");
  const b=JSON.parse(source.bundleText),ontology=JSON.parse(source.ontologyText);
  if(id==="fixture-excerpts")b.reviews.forEach((r:{quote_excerpt:string},i:number)=>{r.quote_excerpt=Object.values(excerptCases)[i%Object.keys(excerptCases).length];});
  if(id==="fixture-one-rating"){
    b.ratings=b.ratings.filter((r:{scale_max:number})=>r.scale_max===10);
    for(const review of b.reviews)if(review.rating?.scale_max!==10)review.rating=null;
  }
  if(id==="fixture-unknown-release")for(const review of b.reviews)review.release_id=null;
  if(id==="fixture-ranking" || id==="fixture-zero"){
    const counts=id==="fixture-zero" ? [0,0,0,0,0,0,0,0] : [4,4,8,1,2,0,3,0];
    const families=["fruity","floral","peaty","cereal","woody","feinty","spicy","sulphury"];
    b.fingerprints.forEach((fp:{concept_counts:{concept_id:string;count:number}[]})=>{fp.concept_counts.forEach(c=>{const i=families.indexOf(c.concept_id);if(i>=0)c.count=counts[i];});});
    if(id==="fixture-zero")b.fingerprints.forEach((fp:{concept_counts:unknown[]})=>{fp.concept_counts=[];});
  }
  const canonical=id === "fixture-old-a" ? "fixture-expression-a" : id;
  const row:ExpressionRow={expression_id:canonical,display_name:b.expressions[0].display_name,review_count:b.reviews.length,card:b.expressions[0],profile:{fingerprints:b.fingerprints,ratings:b.ratings}};
  const reviews=b.reviews.filter((r:{review_id:string})=>r.review_id>cursor).slice(0,REVIEW_PAGE_SIZE+1).map((doc:{release_id:string|null})=>({doc,release:doc.release_id ? b.releases[0] : null}));
  return {state:"ready",requestedId:id,whisky:withRelated(projectWhisky(row,ontology.concepts,reviews),id==="fixture-one-related")};
}

function withRelated(data: import('../../src/lib/whisky-data.ts').WhiskyData,one=false) {
 const candidates=(one?[2]:[2,5,8,11,14,17]).map(i=>catalogWhisky(i)).map(b=>({...b,meta:b.facts}));
 data.related=similarWhiskies({...data,meta:data.facts},buildSimilarityIndex(candidates));return data;
}
