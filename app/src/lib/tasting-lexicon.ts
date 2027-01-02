export interface LexiconConcept {concept_id:string;label:string;level:string;family:string|null;aliases?:string[];source_terms?:Record<string,string[]>|string[]}
export interface AliasRow {term:string;conceptIds:string[];kind:'direct'|'ask';line:number}
export interface LexiconEntry {term:string;tokens:string[];conceptIds:string[];kind:'direct'|'ask'}
export interface Lexicon {entries:LexiconEntry[];concepts:Record<string,Pick<LexiconConcept,'concept_id'|'label'|'level'|'family'>>}
export function byteOrder(a:string,b:string){const encoder=new TextEncoder(),x=encoder.encode(a),y=encoder.encode(b);for(let i=0;i<Math.min(x.length,y.length);i++)if(x[i]!==y[i])return x[i]-y[i];return x.length-y.length;}
export function normalise(text:string){return (text.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/['’]/gu,'').match(/[\p{L}\p{N}]+/gu)??[]).join(' ');}
const bad=(line:number,message:string):never=>{throw Error(`Alias CSV line ${line}: ${message}`);};
function cells(line:string,n:number){
 const values:string[]=[];let value='',quoted=false,closed=false;
 for(let i=0;i<line.length;i++){
  const c=line[i];if(quoted){if(c==='"'){if(line[i+1]==='"'){value+='"';i++;}else{quoted=false;closed=true;}}else value+=c;}
  else if(c===','){values.push(value);value='';closed=false;}
  else if(c==='"'){if(value||closed)bad(n,'unexpected quote');quoted=true;}
  else{if(closed)bad(n,'characters after closing quote');value+=c;}
 }
 if(quoted)bad(n,'unclosed quote');values.push(value);return values;
}
export function parseAliasCsv(csv:string):AliasRow[]{
 const lines=csv.replace(/^\uFEFF/u,'').split(/\r?\n/u);while(lines.at(-1)==='')lines.pop();
 const header=cells(lines[0]??'',1);if(header.length!==3||header.join(',')!=='term,concept_ids,kind')bad(1,'expected term,concept_ids,kind header');
 const seen=new Set<string>();return lines.slice(1).map((line,i)=>{
  const n=i+2,row=cells(line,n);if(row.length!==3)bad(n,'expected three columns');const [term,ids,kind]=row;
  if(!term||normalise(term)!==term)bad(n,'term must be lower-case, unaccented, normalised words');
  if(seen.has(term))bad(n,`duplicate term "${term}"`);seen.add(term);
  const conceptIds=ids.split(' ');if(conceptIds.some(id=>!id)||new Set(conceptIds).size!==conceptIds.length)bad(n,'concept ids must be distinct and space-separated');
  if(kind!=='direct'&&kind!=='ask')bad(n,'kind must be direct or ask');
  if(kind==='direct'&&conceptIds.length!==1||kind==='ask'&&conceptIds.length<2)bad(n,`${kind} has the wrong number of concept ids`);
  return {term,conceptIds,kind:kind as AliasRow['kind'],line:n};
 });
}
export function buildLexicon(concepts:LexiconConcept[],aliases:AliasRow[]):Lexicon{
 const known=new Map(concepts.map(c=>[c.concept_id,c])),terms=new Map<string,Set<string>>(),asked=new Set<string>();
 const add=(term:string,id:string)=>{const t=normalise(term);if(!t)return;const ids=terms.get(t)??new Set<string>();ids.add(id);terms.set(t,ids);};
 for(const c of concepts){if(c.level==='other')continue;const source=Array.isArray(c.source_terms)?c.source_terms:Object.values(c.source_terms??{}).flat();for(const term of [c.label,...c.aliases??[],...source])add(term,c.concept_id);}
 const seenAliases=new Set<string>();
 for(const row of aliases){
  if(seenAliases.has(row.term))bad(row.line,`duplicate term ${row.term}`);seenAliases.add(row.term);
  if(row.kind!=='direct'&&row.kind!=='ask'||new Set(row.conceptIds).size!==row.conceptIds.length||row.kind==='direct'&&row.conceptIds.length!==1||row.kind==='ask'&&row.conceptIds.length<2)bad(row.line,'invalid kind or candidate count');
  if(!row.term||normalise(row.term)!==row.term)bad(row.line,'term is not normalised');
  for(const id of row.conceptIds){const c=known.get(id);if(!c)bad(row.line,`unknown concept id ${id}`);else if(c.level==='other')bad(row.line,`other concept ${id} cannot be matched`);}
  const old=terms.get(row.term);
  if(row.kind==='direct'&&old){const id=row.conceptIds[0];bad(row.line,`${old.size===1&&old.has(id)?'redundant':'conflicting'} direct term "${row.term}": ontology ${[...old].sort(byteOrder).join(', ')}; CSV ${id}`);}
  if(row.kind==='ask')asked.add(row.term);for(const id of row.conceptIds)add(row.term,id);
 }
 const entries=[...terms].map(([term,ids]):LexiconEntry=>({term,tokens:term.split(' '),conceptIds:[...ids].sort(byteOrder),kind:ids.size>1||asked.has(term)?'ask':'direct'})).sort((a,b)=>b.tokens.length-a.tokens.length||byteOrder(a.term,b.term));
 return {entries,concepts:Object.fromEntries(concepts.map(c=>[c.concept_id,{concept_id:c.concept_id,label:c.label,level:c.level,family:c.family}]))};
}
