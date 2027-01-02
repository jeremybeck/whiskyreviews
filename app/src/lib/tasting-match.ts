import {normalise,byteOrder,type Lexicon} from './tasting-lexicon.ts';
export {normalise} from './tasting-lexicon.ts';
export interface Span {start:number;end:number}
export interface WordSource {term:string;text:string;span:Span|null}
export interface Selection extends WordSource {conceptId:string}
export interface Ask extends WordSource {conceptIds:string[]}
export interface MatchContext {lexicon:Lexicon;selectedIds:string[];mentions:Record<string,number>;phaseTastings:number;removed:{term:string;conceptId:string}[];cap?:number}
export interface MatchResult {selected:Selection[];asks:Ask[];skipped:Ask[];unmatched:WordSource[];overflow:Selection[];others:(Selection&{count:number})[]}
interface Token {value:string;start:number;end:number;clause:number;boundary:boolean}
const negators=new Set(['no','not','without','lacks','lack','lacking','never','none','nor','neither','zero','minimal','hardly','barely','scarcely','absence','absent','missing','devoid','isnt','arent','wasnt','werent','doesnt','dont','didnt','wont','cant','cannot','couldnt','wouldnt','shouldnt','hasnt','havent','hadnt','aint']);
const qualifiers=new Set(['only','just','merely','simply']);
const stops=new Set(['a','an','and','the','of','with','but','very','quite','like','some','is','it','its']);
function tokenize(raw:string){
 const tokens:Token[]=[];let clause=0,end=0;
 for(const match of raw.matchAll(/[\p{L}\p{N}][\p{L}\p{N}\p{M}]*(?:['’][\p{L}\p{N}\p{M}]+)*/gu)){
  if(/[.,;:!?()\r\n]/u.test(raw.slice(end,match.index)))clause++;
  const value=normalise(match[0]),boundary=value==='but'||value==='however';if(boundary)clause++;
  tokens.push({value,start:match.index,end:match.index+match[0].length,clause,boundary});if(boundary)clause++;end=match.index+match[0].length;
 }return tokens;
}
const same=(typed:string,term:string)=>typed===term||typed===term+'s'||typed===term+'es'||term.endsWith('y')&&typed===term.slice(0,-1)+'ies';
export function matchWords(text:string,context:MatchContext):MatchResult{
 const cap=context.cap??6;if(!Number.isSafeInteger(cap)||cap<0)throw Error('Invalid match cap');
 const result:MatchResult={selected:[...new Set(context.selectedIds)].map(conceptId=>({conceptId,term:'',text:'',span:null})),asks:[],skipped:[],unmatched:[],overflow:[],others:[]};
 const selected=new Set(context.selectedIds),encountered=new Set(context.selectedIds),asked=new Set<string>(),askedTerms=new Set<string>(),consumed=new Set<number>(),tokens=tokenize(text);
 const removed=new Set(context.removed.map(r=>JSON.stringify([normalise(r.term),r.conceptId])));
 const count=(id:string)=>Number.isFinite(context.mentions[id])&&context.mentions[id]>0?context.mentions[id]:0;
 const order=(a:string,b:string)=>count(b)-count(a)||byteOrder(a,b);
 // Carry negation only across a single conjunction immediately between matches.
 let previous:{last:number;start:number;mode:'skip'|'ask'|null}|undefined;
 for(let i=0;i<tokens.length;){
  if(tokens[i].boundary){i++;continue;}
  const matching=context.lexicon.entries.filter(e=>e.tokens.length<=4&&e.tokens.every((word,j)=>tokens[i+j]?.clause===tokens[i].clause&&same(tokens[i+j].value,word))),found=matching[0];
  if(!found){i++;continue;}const last=i+found.tokens.length-1;for(let j=i;j<=last;j++)consumed.add(j);
  let negator=-1;for(let j=i-1;j>=Math.max(0,i-3);j--)if(tokens[j].clause===tokens[i].clause&&(negators.has(tokens[j].value)||tokens[j].value==='free'&&tokens[j+1]?.value==='of'&&j+1<i)){negator=j;break;}
  const joined=previous?.mode&&previous.last+2===i&&tokens[previous.last].clause===tokens[i].clause&&['or','nor','and'].includes(tokens[i-1].value);
  const postFree=tokens[last+1]?.clause===tokens[i].clause&&tokens[last+1].value==='free';
  let mode:'skip'|'ask'|null=negator>=0?(tokens[negator].value==='not'&&qualifiers.has(tokens[negator+1]?.value)?'ask':'skip'):null;
  let sourceStart=negator>=0?negator:i;
  if(joined){mode=tokens[i-1].value==='and'?'ask':previous!.mode;sourceStart=previous!.start;}
  if(postFree)mode='skip';
  while(mode&&sourceStart>0&&tokens[sourceStart-1].clause===tokens[i].clause&&negators.has(tokens[sourceStart-1].value))sourceStart--;
  const sourceLast=last+Number(postFree);
  const tied=matching.filter(e=>e.tokens.length===found.tokens.length),conceptIds=[...new Set(tied.flatMap(e=>e.conceptIds))].sort(order),ambiguous=conceptIds.length>1||tied.some(e=>e.kind==='ask'),start=tokens[sourceStart].start,end=tokens[sourceLast].end;
  const source={term:found.term,text:text.slice(start,end),span:{start,end}};
  if(mode)for(let j=sourceStart;j<=sourceLast;j++)consumed.add(j);
  previous={last:sourceLast,start:sourceStart,mode};
  if(mode==='skip')result.skipped.push({...source,conceptIds});
  else if(mode==='ask'||ambiguous){
   conceptIds.forEach(id=>asked.add(id));if(!askedTerms.has(found.term)){result.asks.push({...source,conceptIds});askedTerms.add(found.term);}
  }else{
   const conceptId=conceptIds[0];if(!removed.has(JSON.stringify([found.term,conceptId]))&&!encountered.has(conceptId)){
    encountered.add(conceptId);const entry={...source,conceptId};if(result.selected.length<cap){result.selected.push(entry);selected.add(conceptId);}else result.overflow.push(entry);
   }
  }i=sourceLast+1;
 }
 let pending:number[]=[];
 const flush=()=>{if(pending.length){const start=tokens[pending[0]].start,end=tokens[pending.at(-1)!].end;result.unmatched.push({term:normalise(text.slice(start,end)),text:text.slice(start,end),span:{start,end}});pending=[];}};
 tokens.forEach((token,i)=>{
  const bit=token.value==='bit'&&tokens[i-1]?.value==='a'&&tokens[i-1].clause===token.clause;
  if(consumed.has(i)||token.boundary||stops.has(token.value)||bit)flush();else{if(pending.length&&token.clause!==tokens[pending.at(-1)!].clause)flush();pending.push(i);}
 });flush();
 if(context.phaseTastings>=5)result.others=Object.values(context.lexicon.concepts).filter(c=>(c.level==='descriptor'||c.level==='subfamily')&&!selected.has(c.concept_id)&&!asked.has(c.concept_id)&&count(c.concept_id)>0).sort((a,b)=>order(a.concept_id,b.concept_id)).slice(0,3).map(c=>({conceptId:c.concept_id,term:normalise(c.label),text:c.label,span:null,count:count(c.concept_id)}));
 return result;
}
