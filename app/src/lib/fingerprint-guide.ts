import { FAMILIES, type Family, type PhaseData, type WhiskyData } from "./whisky-data";

// Approved illustrative fixture from a89a1ec revision-data.ts; family totals only.
// Illustrative numbers only. No catalog, review, rating or person data is read.
const sampleCounts: Record<Family, readonly [number,number,number]> = {
  fruity:[25,40,12], floral:[4,3,1], peaty:[85,79,73], cereal:[8,12,6],
  woody:[35,31,37], feinty:[12,10,15], spicy:[27,35,23], sulphury:[3,2,2],
};
function samplePhase(index:number):PhaseData {
  return {total:104,families:Object.fromEntries(FAMILIES.map(f=>[f,sampleCounts[f][index]])) as Record<Family,number>,notes:[]};
}
export const guideSample: WhiskyData = {
  id:"illustrative-sample",name:"a sample whisky",facts:[],tastingCount:104,
  phases:{nose:samplePhase(0),palate:samplePhase(1),finish:samplePhase(2)},
  pooledRating:null,ratings:[],reviews:[],labels:{},hasMore:false,nextCursor:null,
};

// Only the current product's local whisky pages (or Home) can be a return target.
export function guideReturn(value: unknown): string {
  if(typeof value!=="string" || /[\\\u0000-\u0020]/.test(value))return "/";
  try {
    const url=new URL(value,"https://guide.invalid");
    if(!value.startsWith("/") || url.origin!=="https://guide.invalid" ||
      !(url.pathname==="/" || /^\/whisky\/[^/]+$/.test(url.pathname)))return "/";
    return url.pathname+url.search+url.hash;
  } catch {return "/";}
}
