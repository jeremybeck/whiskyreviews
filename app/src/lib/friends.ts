import {FAMILIES,PHASES,type Phase,type Family,type PhaseData,type Concept,type Evidence} from './whisky-data.ts';
import {googleDisplayName} from './member-name.ts';
export interface FriendTasting {id:string;name:string;initials:string;rating:number;picks:Record<Phase,string[]>;words:Record<Phase,string>;createdAt:string}
export interface FriendsData {total:number;ratingTenths:number;rows:FriendTasting[];phases:Record<Phase,PhaseData>;pagePhases:Record<Phase,PhaseData>;labels:Record<string,string>;next:string|null}
export const FRIEND_PAGE_SIZE=10;
export const phaseMap=<T,>(make:(p:Phase)=>T):Record<Phase,T>=>({nose:make('nose'),palate:make('palate'),finish:make('finish')});
export const safeFriendName=(value:unknown)=>googleDisplayName(value);
export function friendInitials(name:string){const words=name.trim().split(/\s+/u);return [words[0],...(words.length>1?[words.at(-1)!]:[])].map(w=>Array.from(w)[0]??'').join('').toUpperCase();}
export const sharedWords=(text:unknown)=>typeof text==='string'?text.slice(0,1000).replace(/[^\s<>@]+@[^\s<>@]+\.[^\s<>]+/gu,'[email hidden]'):'';
export function ratingTenths(sumHalfPoints:number,total:number):number{
 if(!total)return 0;return Number((BigInt(10)*BigInt(sumHalfPoints)+BigInt(total))/(BigInt(2)*BigInt(total)));
}
export function conceptClosure(concepts:Concept[]){
 const known=new Map(concepts.map(c=>[c.concept_id,c]));
 return concepts.flatMap(c=>{const result:{id:string;ancestor:string}[]=[],seen=new Set<string>();let id:string|null=c.concept_id;
  while(id&&known.has(id)&&!seen.has(id)&&seen.size<64){seen.add(id);result.push({id:c.concept_id,ancestor:id});id=known.get(id)!.parent_id;}return result;});
}
export function friendPhases(rows:Pick<FriendTasting,'picks'>[],concepts:Concept[]):Record<Phase,PhaseData>{
 const closure=conceptClosure(concepts),ancestors=new Map<string,string[]>();for(const c of closure)ancestors.set(c.id,[...(ancestors.get(c.id)??[]),c.ancestor]);
 return phaseMap(p=>{
  const counts=new Map<string,{count:number;directCount:number}>();
  for(const row of rows){const direct=new Set(row.picks[p]),rolled=new Set(row.picks[p].flatMap(id=>ancestors.get(id)??[]));for(const id of rolled){const old=counts.get(id)??{count:0,directCount:0};counts.set(id,{count:old.count+1,directCount:old.directCount+Number(direct.has(id))});}}
  return phaseFromCounts(rows.filter(row=>row.picks[p].length>0).length,concepts,[...counts].map(([id,c])=>({id,n:c.count,direct:c.directCount})));
 });
}
export function phaseFromCounts(total:number,concepts:Concept[],counts:{id:string;n:number;direct:number}[]):PhaseData{
 const vocabulary=new Map(concepts.map(c=>[c.concept_id,c]));
 const notes:Evidence[]=counts.flatMap(row=>{const c=vocabulary.get(row.id);return c&&row.n>0?[{id:row.id,label:c.label,level:c.level,family:FAMILIES.includes(c.family as Family)?c.family as Family:null,parent:c.parent_id,count:row.n,directCount:row.direct}]:[];}).sort((a,b)=>b.count-a.count||(a.id<b.id?-1:a.id>b.id?1:0));
 return {total,families:Object.fromEntries(FAMILIES.map(f=>[f,counts.find(c=>c.id===f)?.n??0])) as Record<Family,number>,notes};
}
function addCounts(a:number,b:number){
 if(!Number.isSafeInteger(a)||!Number.isSafeInteger(b)||a<0||b<0)throw Error('Invalid evidence count');
 const sum=BigInt(a)+BigInt(b);if(sum>BigInt(Number.MAX_SAFE_INTEGER))throw Error('Evidence count too large');return Number(sum);
}
export function combinePhases(reddit:Record<Phase,PhaseData>,friends:Record<Phase,PhaseData>):Record<Phase,PhaseData>{
 return phaseMap(p=>{const notes=new Map<string,Evidence>();for(const row of [...reddit[p].notes,...friends[p].notes]){const old=notes.get(row.id);notes.set(row.id,{...row,count:addCounts(row.count,old?.count??0),directCount:addCounts(row.directCount,old?.directCount??0)});}
  return {total:addCounts(reddit[p].total,friends[p].total),families:Object.fromEntries(FAMILIES.map(f=>[f,addCounts(reddit[p].families[f],friends[p].families[f])])) as Record<Family,number>,notes:[...notes.values()].sort((a,b)=>b.count-a.count||(a.id<b.id?-1:a.id>b.id?1:0))};});
}
export function qualifiesPlot(friendN:number,friendTotal:number,redditN:number,redditTotal:number):boolean{
 if(friendTotal<2||redditTotal<=0)return false;
 const delta=BigInt(friendN)*BigInt(redditTotal)-BigInt(redditN)*BigInt(friendTotal);
 return (delta<BigInt(0)?-delta:delta)*BigInt(5)>=BigInt(friendTotal)*BigInt(redditTotal)*BigInt(2);
}
export function plotTwist(reddit:Record<Phase,PhaseData>,visible:Record<Phase,PhaseData>){
 const choices=PHASES.flatMap((p,pi)=>[...new Map([...reddit[p].notes,...visible[p].notes].map(n=>[n.id,n])).values()].filter(n=>n.family!==null&&n.level!=='other').flatMap(n=>{
  const f=visible[p].notes.find(r=>r.id===n.id)?.count??0,r=reddit[p].notes.find(r=>r.id===n.id)?.count??0,ft=visible[p].total,rt=reddit[p].total;
  if(!qualifiesPlot(f,ft,r,rt))return [];
  return [{phase:p,label:n.label,friendN:f,friendTotal:ft,redditN:r,redditTotal:rt,pi,id:n.id,gap:(BigInt(f)*BigInt(rt)-BigInt(r)*BigInt(ft))<BigInt(0)?BigInt(r)*BigInt(ft)-BigInt(f)*BigInt(rt):BigInt(f)*BigInt(rt)-BigInt(r)*BigInt(ft)}];
 }));
 const top=choices.sort((a,b)=>{const left=BigInt(a.gap)*BigInt(b.friendTotal)*BigInt(b.redditTotal),right=BigInt(b.gap)*BigInt(a.friendTotal)*BigInt(a.redditTotal);return left===right?a.pi-b.pi||(a.id<b.id?-1:a.id>b.id?1:0):left>right?-1:1;})[0];if(!top)return null;const {gap,...result}=top;return result;
}
