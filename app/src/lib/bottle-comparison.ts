import {FAMILIES,type Family,type Concept,type Phase} from './whisky-data.ts';
import {memberPrint} from './member-print.ts';

export const COMPARISON_PHASE:Phase='palate';
export const comparisonPhaseLabel=()=>COMPARISON_PHASE[0].toUpperCase()+COMPARISON_PHASE.slice(1);
export interface ComparisonCounts {total:number;counts:Record<Family,number>}
export const emptyComparison=():ComparisonCounts=>({total:0,counts:Object.fromEntries(FAMILIES.map(f=>[f,0])) as Record<Family,number>});
// Reuse Reveal's family mapping and per-tasting deduplication, with this section's
// explicitly narrower denominator: only tastings which describe the selected phase.
export function memberComparison(tastings:Parameters<typeof memberPrint>[0],concepts:Concept[]):ComparisonCounts {
 const print=memberPrint(tastings.filter(t=>t.picks[COMPARISON_PHASE].length>0),concepts);
 return {total:print.total,counts:print.counts[COMPARISON_PHASE]};
}
export const familyLabel=(f:Family)=>f[0].toUpperCase()+f.slice(1);
export function leadingFamilies(side:ComparisonCounts):Family[]{
 const highest=Math.max(...FAMILIES.map(f=>side.counts[f]));
 return side.total>0&&highest>0?FAMILIES.filter(f=>side.counts[f]===highest):[];
}
export function leaderWords(leaders:Family[],capitalized:boolean){
 return leaders.map((f,i)=>(i===0?'':i===leaders.length-1?' and ':', ')+(capitalized?familyLabel(f):f)).join('');
}
export function compareFamilies(you:ComparisonCounts,bottle:ComparisonCounts){
 const yours=leadingFamilies(you),theirs=leadingFamilies(bottle);
 if(!yours.length||!theirs.length)return {state:'empty'} as const;
 const same=yours.length===theirs.length&&yours.every((f,i)=>f===theirs[i]),tied=yours.length>1||theirs.length>1;
 return {state:'ready',yours,theirs,tied,same,
  verdict:same?`You both lean ${leaderWords(yours,tied)}.`:`You lean ${leaderWords(yours,tied)}; this bottle leans ${leaderWords(theirs,tied)}.`,
  early:you.total<5?`Early read: ${you.total} ${you.total===1?'tasting':'tastings'}`:null} as const;
}
