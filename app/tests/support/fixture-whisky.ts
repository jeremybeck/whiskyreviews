import { syntheticCatalog } from "./catalog-fixture.ts";
import { projectWhisky, type WhiskyResult, type ExpressionRow, REVIEW_PAGE_SIZE } from "../../src/lib/whisky-data.ts";
export async function fixtureWhisky(id: string, cursor: string): Promise<WhiskyResult> {
  if (id === "fixture-not-loaded") return { state:"not_loaded" };
  if (id === "fixture-error") return { state:"error" };
  if (!["fixture-expression-a","fixture-old-a","fixture-early","fixture-no-ratings","fixture-loading"].includes(id)) return { state:"not_found" };
  if (id === "fixture-loading") await new Promise((resolve)=>setTimeout(resolve,4000));
  const source=await syntheticCatalog(id==="fixture-early" ? 3 : 14,id!=="fixture-no-ratings" && id!=="fixture-early");
  const b=JSON.parse(source.bundleText),ontology=JSON.parse(source.ontologyText);
  const canonical=id === "fixture-old-a" ? "fixture-expression-a" : id;
  const row:ExpressionRow={expression_id:canonical,display_name:b.expressions[0].display_name,review_count:b.reviews.length,card:b.expressions[0],profile:{fingerprints:b.fingerprints,ratings:b.ratings}};
  const reviews=b.reviews.filter((r:{review_id:string})=>r.review_id>cursor).slice(0,REVIEW_PAGE_SIZE+1).map((doc:{release_id:string|null})=>({doc,release:doc.release_id ? b.releases[0] : null}));
  return {state:"ready",requestedId:id,whisky:projectWhisky(row,ontology.concepts,reviews)};
}
