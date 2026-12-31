import {FAMILIES,PHASES,type Family,type Phase,type Concept,type WhiskyData,type PhaseData} from './whisky-data.ts';
export interface MentionSnapshot {total:number;counts:Record<Phase,Record<Family,number>>}
export interface TastingReveal {before:MentionSnapshot;after:MentionSnapshot}
export const emptyPrint=():MentionSnapshot=>({total:0,counts:Object.fromEntries(PHASES.map(p=>[p,Object.fromEntries(FAMILIES.map(f=>[f,0]))])) as MentionSnapshot['counts']});
export function conceptFamilies(concepts:Concept[]){
 return new Map(concepts.flatMap(c=>{const f=c.family??c.concept_id;return FAMILIES.includes(f as Family)?[[c.concept_id,f as Family] as const]:[];}));
}
// A family contributes at most once per tasting per phase, even with several related picks.
// Every own tasting is a denominator, including phases without picks; ratings do not weight mentions.
export function memberPrint(tastings:{picks:Record<Phase,string[]>}[],concepts:Concept[]):MentionSnapshot {
 const result=emptyPrint(),families=conceptFamilies(concepts);result.total=tastings.length;
 for(const tasting of tastings)for(const p of PHASES)for(const f of new Set(tasting.picks[p].flatMap(id=>families.has(id)?[families.get(id)!]:[])))result.counts[p][f]++;
 return result;
}
export function printData(snapshot:MentionSnapshot):Pick<WhiskyData,'name'|'tastingCount'|'phases'>{
 const phase=(p:Phase):PhaseData=>({total:snapshot.total,families:snapshot.counts[p],notes:[]});
 return {name:'your taste after this tasting',tastingCount:snapshot.total,phases:{nose:phase('nose'),palate:phase('palate'),finish:phase('finish')}};
}
export const meanMentionPercent=(snapshot:MentionSnapshot,f:Family)=>snapshot.total?Math.round(PHASES.reduce((n,p)=>n+snapshot.counts[p][f]/snapshot.total,0)/PHASES.length*100):0;
export function printChanges({before,after}:TastingReveal){
 if(!before.total)return [];
 return FAMILIES.map((family,order)=>{const b=meanMentionPercent(before,family),a=meanMentionPercent(after,family);return {family,before:b,after:a,change:a-b,order};})
  .filter(r=>Math.abs(r.change)>=1).sort((a,b)=>Math.abs(b.change)-Math.abs(a.change)||a.order-b.order).slice(0,3);
}
