import { FAMILIES, PHASES, type Family, type WhiskyData } from './whisky-data.ts';

export type SimilarityBottle = Pick<WhiskyData, 'id' | 'name' | 'tastingCount' | 'phases'> & { meta: string[] };
export interface Recommendation extends SimilarityBottle { similarity: number; reason: string }
export interface SimilarityIndex { bottles: SimilarityBottle[]; prior: number[][] }
export const MIN_PHASE_TASTINGS = 10;
// Ten prior tastings shrink sparse source/candidate rates toward the pooled catalog.
export const PRIOR_TASTINGS = 10;
const compare = (a: string, b: string) => a < b ? -1 : a > b ? 1 : 0;
export function resolveSimilarityId(id: string, redirects: ReadonlyMap<string, string>): string | null {
  const seen = new Set<string>();
  while (redirects.has(id)) {
    if (seen.has(id) || seen.size >= 64) return null;
    seen.add(id); id = redirects.get(id)!;
  }
  return id;
}
function valid(bottle: SimilarityBottle,weighted=false): boolean {
  const number=(n:number)=>weighted?Number.isFinite(n)&&n<=Number.MAX_SAFE_INTEGER:Number.isSafeInteger(n);
  return PHASES.every(p => number(bottle.phases[p].total) && bottle.phases[p].total >= 0 &&
    FAMILIES.every(f => number(bottle.phases[p].families[f]) && bottle.phases[p].families[f] >= 0 && bottle.phases[p].families[f] <= bottle.phases[p].total));
}
export function buildSimilarityIndex(bottles: SimilarityBottle[], redirects: ReadonlyMap<string,string> = new Map()): SimilarityIndex {
  const canonical = bottles.filter(b => valid(b) && resolveSimilarityId(b.id, redirects) === b.id).sort((a,b) => compare(a.id,b.id));
  const prior = PHASES.map(p => {
    const total = canonical.reduce((sum,b) => sum+b.phases[p].total,0);
    return FAMILIES.map(f => total ? canonical.reduce((sum,b) => sum+b.phases[p].families[f],0)/total : 0);
  });
  return { bottles: canonical, prior };
}
export function smoothedRates(bottle: SimilarityBottle, index: SimilarityIndex): number[][] {
  return PHASES.map((p,i) => FAMILIES.map((f,j) => (bottle.phases[p].families[f]+PRIOR_TASTINGS*index.prior[i][j])/(bottle.phases[p].total+PRIOR_TASTINGS)));
}
const reasonLabels: Record<Family,string> = {fruity:'fruit',floral:'floral notes',peaty:'peat smoke',cereal:'cereal notes',woody:'wood notes',feinty:'feinty notes',spicy:'spice',sulphury:'sulphury notes'};
// Similarity = 1 - RMS distance between smoothed family mention rates, equally
// weighted across the source's observed phases. It is a distance score, not a probability.
export function similarWhiskies(source: SimilarityBottle, index: SimilarityIndex, redirects: ReadonlyMap<string,string> = new Map(),options:{weightedSource?:boolean;limit?:number;idTies?:boolean;excludeSource?:boolean}={}): Recommendation[] {
  const id = options.excludeSource===false?source.id:resolveSimilarityId(source.id,redirects);
  if (!id || !valid(source,options.weightedSource)) return [];
  const active = PHASES.map((p,i) => source.phases[p].total > 0 ? i : -1).filter(i => i >= 0);
  if (!active.length) return [];
  const rates = smoothedRates(source,index);
  const results: Recommendation[] = [];
  for (const candidate of index.bottles) {
    if ((options.excludeSource!==false && candidate.id === id) || !PHASES.every(p => candidate.phases[p].total >= MIN_PHASE_TASTINGS)) continue;
    const other = smoothedRates(candidate,index);
    const shared = FAMILIES.map((family,j) => ({family,j,weight:active.reduce((sum,i) => {
      const p=PHASES[i];
      return sum+(source.phases[p].families[family]>0 && candidate.phases[p].families[family]>0 ? Math.min(rates[i][j],other[i][j]) : 0);
    },0)})).filter(x=>x.weight>0).sort((a,b)=>b.weight-a.weight || a.j-b.j).slice(0,2);
    if (!shared.length) continue; // A prior alone cannot invent shared evidence or a reason.
    const distance = active.reduce((sum,i) => sum+FAMILIES.reduce((s,_,j)=>s+(rates[i][j]-other[i][j])**2,0),0)/(active.length*FAMILIES.length);
    results.push({...candidate,similarity:1-Math.sqrt(distance),reason:`Heavy on ${shared.map(x=>reasonLabels[x.family]).join(' and ')}, like this one.`});
  }
  // Exact score ties use normalized name, then canonical ID, independent of input order/locale.
  return results.sort((a,b)=>b.similarity-a.similarity || (options.idTies?0:compare(a.name.normalize('NFKC').toLowerCase(),b.name.normalize('NFKC').toLowerCase())) || compare(a.id,b.id)).slice(0,options.limit??5);
}
