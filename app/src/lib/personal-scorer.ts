import {FAMILIES,PHASES,type Concept,type Family,type Phase,type PhaseData} from './whisky-data.ts';
import {conceptFamilies,memberPrint,type MentionSnapshot} from './member-print.ts';
import {resolveSimilarityId,similarWhiskies,type SimilarityBottle,type SimilarityIndex,type Recommendation} from './whisky-similarity.ts';
export interface PersonalTasting {expressionId:string;rating:number;picks:Record<Phase,string[]>}
export interface PersonalInput {tastings:PersonalTasting[];picks:string[];excluded:string[];concepts:Concept[];redirects:Map<string,string>}
export interface PersonalPage {tastingCount:number;pickCount:number;previewTotal:number;print:MentionSnapshot;familiar:Recommendation[];sideways:Recommendation[];eligibleCount:number}
const compare=(a:string,b:string)=>a<b?-1:a>b?1:0;
const canonical=(ids:string[],r:Map<string,string>)=>[...new Set(ids.flatMap(id=>{const c=resolveSimilarityId(id,r);return c?[c]:[];}))];
export function startingPool(index:SimilarityIndex){return index.bottles.filter(b=>b.tastingCount>=5).sort((a,b)=>b.tastingCount-a.tastingCount||compare(a.id,b.id));}
const phaseRecord=(make:(p:Phase)=>PhaseData)=>({nose:make('nose'),palate:make('palate'),finish:make('finish')});
export function seedBottle(seeds:SimilarityBottle[]):SimilarityBottle{
 return {id:'personal-preview',name:'your starting-picks preview',meta:[],tastingCount:seeds.reduce((n,b)=>n+b.tastingCount,0),phases:phaseRecord(p=>({total:seeds.reduce((n,b)=>n+b.phases[p].total,0),families:Object.fromEntries(FAMILIES.map(f=>[f,seeds.reduce((n,b)=>n+b.phases[p].families[f],0)])) as Record<Family,number>,notes:[]}))};
}
export function personalSource(input:PersonalInput,index:SimilarityIndex):SimilarityBottle{
 const catalog=new Map(index.bottles.map(b=>[b.id,b])),seeds=canonical(input.picks,input.redirects).sort(compare).flatMap(id=>catalog.get(id)??[]),families=conceptFamilies(input.concepts);
 // Stable addition order matters now that catalog mention rates can be fractional.
 const key=(t:PersonalTasting)=>JSON.stringify(PHASES.map(p=>[...t.picks[p]].sort(compare)));
 const own=input.tastings.filter(t=>Number.isFinite(t.rating)&&t.rating>=1&&t.rating<=10).sort((a,b)=>compare(a.expressionId,b.expressionId)||a.rating-b.rating||compare(key(a),key(b))),weight=own.reduce((n,t)=>n+t.rating,0);
 const phases=phaseRecord(p=>{
  const observed=seeds.filter(b=>b.phases[p].total>0),seedWeight=observed.length?Math.max(0,3-own.length):0,total=own.length+seedWeight;
  const votes=own.map(t=>{
   const selected=new Set(t.picks[p].map(id=>families.get(id))),id=resolveSimilarityId(t.expressionId,input.redirects),b=id?catalog.get(id)?.phases[p]:undefined;
   // Any own pick wins, even if its family cannot be mapped. Missing/thin/low-
   // rated phases add zero, preserving the existing denominator and seed weight.
   return FAMILIES.map(f=>t.picks[p].length?Number(selected.has(f)):t.rating>=6&&b&&b.total>=5?b.families[f]/b.total:0);
  });
  const counts=Object.fromEntries(FAMILIES.map((f,i)=>{
   const ownRate=weight?own.reduce((n,t,j)=>n+votes[j][i]*t.rating,0)/weight:0;
   const seedRate=observed.length?observed.reduce((n,b)=>n+b.phases[p].families[f]/b.phases[p].total,0)/observed.length:0;
   return [f,Math.min(total,Math.max(0,ownRate*own.length+seedRate*seedWeight))];
  }));return {total,families:counts as Record<Family,number>,notes:[]};
 });
 return {id:'personal-source',name:'your taste',meta:[],tastingCount:own.length,phases};
}
export function leadingFamily(b:SimilarityBottle):Family|null{
 const scores=FAMILIES.map((f,i)=>({f,i,n:PHASES.reduce((n,p)=>n+(b.phases[p].total?b.phases[p].families[f]/b.phases[p].total:0),0)})).sort((a,b)=>b.n-a.n||a.i-b.i);return scores[0].n>0?scores[0].f:null;
}
export function personalRecommendations(input:PersonalInput,index:SimilarityIndex):PersonalPage{
 const source=personalSource(input,index),core=leadingFamily(source),ids=canonical(input.picks,input.redirects),seeds=ids.flatMap(id=>index.bottles.find(b=>b.id===id)??[]);
 const excluded=new Set(canonical([...input.excluded,...input.picks,...input.tastings.map(t=>t.expressionId)],input.redirects));
 const anchors=canonical([...input.tastings.slice().sort((a,b)=>b.rating-a.rating||compare(a.expressionId,b.expressionId)).map(t=>t.expressionId),...ids],input.redirects).flatMap(id=>index.bottles.find(b=>b.id===id)??[]);
 const fallback=input.tastings.length?'your tastings':'your starting picks',anchorBottle=anchors.find(b=>leadingFamily(b)===core),anchor=anchorBottle?.name??fallback;
 const rate=(b:SimilarityBottle,f:Family)=>PHASES.reduce((n,p)=>n+(b.phases[p].total?b.phases[p].families[f]/b.phases[p].total:0),0)/3;
 const rows=core?similarWhiskies(source,index,input.redirects,{weightedSource:true,idTies:true,excludeSource:false,limit:index.bottles.length}).filter(b=>!excluded.has(b.id)):[];
 const familiar:Recommendation[]=[],sideways:Recommendation[]=[];
 for(const b of rows){const lead=leadingFamily(b);if(lead===core){if(familiar.length<5)familiar.push({...b,reason:`Like ${anchor}: both lead with ${core} notes.`});}
  else if(lead&&core&&PHASES.reduce((n,p)=>n+(b.phases[p].total?b.phases[p].families[core]/b.phases[p].total:0),0)/3>=.25&&PHASES.reduce((n,p)=>n+(b.phases[p].total?b.phases[p].families[lead]/b.phases[p].total:0)-(source.phases[p].total?source.phases[p].families[lead]/source.phases[p].total:0),0)>0&&sideways.length<5)sideways.push({...b,reason:`Same ${core} core as ${anchorBottle&&rate(b,lead)>rate(anchorBottle,lead)?anchorBottle.name:fallback}, with more ${lead} notes.`});}
 return {tastingCount:input.tastings.length,pickCount:seeds.length,previewTotal:seedBottle(seeds).tastingCount,print:memberPrint(input.tastings,input.concepts),familiar,sideways,eligibleCount:index.bottles.filter(b=>PHASES.every(p=>b.phases[p].total>=10)&&!excluded.has(b.id)).length};
}
