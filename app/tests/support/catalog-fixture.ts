import { join } from "node:path";
import { readFile } from "node:fs/promises";
import { exporterHash, type BundleSource } from "../../src/lib/catalog-contract.ts";
import { FAMILIES, PHASES } from "../../src/lib/whisky-data.ts";
// All names, people, excerpts and URLs here are synthetic. Never load private data in browser proofs.
export async function syntheticCatalog(count = 14, ratings = true): Promise<BundleSource> {
  const bundle = JSON.parse(await readFile(join(process.cwd(),"tests/fixtures/catalog-bundle.fixture.json"), "utf8"));
  const ontology = JSON.parse(await readFile(join(process.cwd(),"tests/fixtures/catalog-ontology.fixture.json"), "utf8"));
  for (const f of FAMILIES) if (!ontology.concepts.some((c: { concept_id: string }) => c.concept_id === f)) ontology.concepts.push({ concept_id:f,label:f.charAt(0).toUpperCase()+f.slice(1),family:f,level:"family",parent_id:null });
  ontology.concepts.push({concept_id:"other.unknown",label:"Unknown",family:null,level:"other",parent_id:null});
  ontology.concepts.push({concept_id:"other.peaty",label:"Other peaty",family:"peaty",level:"other",parent_id:"peaty"});
  bundle.expressions[0].display_name = "Synthetic Oak";
  bundle.expressions[0].attributes = { region:["Fixture coast"],style:["Single malt"] };
  bundle.reviews = Array.from({length:count},(_,i)=>({ ...bundle.reviews[0], review_id:`fixture-review-${String(i).padStart(3,"0")}`,reviewer:`synthetic-taster-${i+1}`,permalink:`https://www.reddit.com/r/Scotch/comments/synthetic${i}/`,quote_excerpt:"Synthetic tasting excerpt. No real review text.",release_id:i===0 ? "fixture-release-a" : null,
    rating:ratings && i < 2 ? { score:i===0 ? 8 : 80,scale_min:0,scale_max:i===0 ? 10 : 100 } : null,
    phases_described:PHASES.filter((_,p)=>i < Math.max(0,count-2-p)),
    picks:Object.fromEntries(PHASES.map((p,index)=>[p,i < Math.max(0,count-6-index*2) ? ["peaty.smoky_burnt.smoke"] : []])) }));
  bundle.fingerprints = PHASES.map((phase,p)=>({expression_id:"fixture-expression-a",phase,phase_review_count:Math.max(0,count-2-p),concept_counts:[...FAMILIES.map((f)=>({concept_id:f,count:f==="peaty" ? Math.max(0,count-6-p*2) : 0,direct_count:0})),...['peaty.smoky_burnt','peaty.smoky_burnt.smoke'].map((id)=>({concept_id:id,count:Math.max(0,count-6-p*2),direct_count:id.endsWith('.smoke') ? Math.max(0,count-6-p*2) : 0}))]}));
  if(count===3){
    bundle.reviews.forEach((r:{phases_described:string[];picks:Record<string,string[]>},i:number)=>{r.phases_described=[...PHASES];r.picks=Object.fromEntries(PHASES.map(p=>[p,i<2 ? ["peaty.smoky_burnt.smoke"] : []]));});
    bundle.fingerprints.forEach((fp:{phase_review_count:number;concept_counts:{concept_id:string;count:number;direct_count:number}[]})=>{fp.phase_review_count=3;fp.concept_counts.forEach(c=>{if(c.concept_id.startsWith("peaty")){c.count=2;c.direct_count=c.concept_id.endsWith(".smoke") ? 2 : 0;}});});
  }
  if(count>2){bundle.reviews[0].picks.nose.push("other.unknown");bundle.fingerprints[0].concept_counts.push({concept_id:"other.unknown",count:1,direct_count:1});}
  if(count>2){bundle.reviews[0].picks.nose.push("other.peaty");bundle.fingerprints[0].concept_counts.push({concept_id:"other.peaty",count:1,direct_count:1});}
  bundle.ratings = ratings && count >= 2 ? [{expression_id:"fixture-expression-a",scale_min:0,scale_max:10,n:1,mean:8,median:8},{expression_id:"fixture-expression-a",scale_min:0,scale_max:100,n:1,mean:80,median:80}] : [];
  bundle.meta.counts.tastings_assigned=count;bundle.meta.counts.tastings_total=count;bundle.meta.counts.accepted_ratings=bundle.ratings.length;
  const source={bundleText:JSON.stringify(bundle),ontologyText:JSON.stringify(ontology)};
  bundle.meta.bundle_hash=exporterHash(source);source.bundleText=JSON.stringify(bundle);return source;
}
