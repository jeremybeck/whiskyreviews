import {readFile,writeFile} from 'node:fs/promises';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import {buildLexicon,parseAliasCsv,byteOrder,type AliasRow,type LexiconConcept} from '../src/lib/tasting-lexicon.ts';
const escape=(s:string)=>s.replaceAll('|','\\|').replace(/[\r\n]/gu,' ');
export function aliasReview(rows:AliasRow[],concepts:LexiconConcept[]){
 buildLexicon(concepts,rows);const known=new Map(concepts.map(c=>[c.concept_id,c])),groups=new Map<string,AliasRow[]>();
 for(const row of rows){const group=[...new Set(row.conceptIds.map(id=>known.get(id)!.family??'Unknown'))].sort(byteOrder).map(f=>f[0].toUpperCase()+f.slice(1)).join(' / ');groups.set(group,[...groups.get(group)??[],row]);}
 const lines=['# Tasting alias review','',`Total rows: ${rows.length} (direct ${rows.filter(r=>r.kind==='direct').length}, ask ${rows.filter(r=>r.kind==='ask').length})`,'','Mark Your call: keep, drop, or another flavour. Ontology labels/aliases/source terms are supplied automatically.','', 'A family word such as "peaty", "fruity" or "woody" selects the family chip itself (for example Peaty), not a single flavour under it.'];
 for(const [group,entries] of [...groups].sort(([a],[b])=>byteOrder(a,b))){lines.push('',`## ${group}`,'','| Word | Becomes | picks/asks | Your call |','|---|---|---|---|');for(const row of [...entries].sort((a,b)=>byteOrder(a.term,b.term)))lines.push(`| ${escape(row.term)} | ${row.conceptIds.map(id=>escape(known.get(id)!.label)).join(' / ')} | ${row.kind==='direct'?'picks':'asks'} | |`);}
 return lines.join('\n')+'\n';
}
async function main(){
 const args=process.argv.slice(2);let output:string|undefined,ontology=fileURLToPath(new URL('../../data/app_bundle/v1/ontology.json',import.meta.url)),aliases=fileURLToPath(new URL('../src/lib/tasting-aliases.csv',import.meta.url));
 for(let i=0;i<args.length;i++){if(args[i]==='--ontology'||args[i]==='--aliases'){const flag=args[i],value=args[++i];if(!value)throw Error(`Missing path for ${flag}`);if(flag==='--ontology')ontology=resolve(value);else aliases=resolve(value);}else if(!output&&!args[i].startsWith('--'))output=resolve(args[i]);else throw Error('Usage: tasting-alias-review.ts [output.md] [--ontology path] [--aliases path]');}
 const data=JSON.parse(await readFile(ontology,'utf8')),table=aliasReview(parseAliasCsv(await readFile(aliases,'utf8')),data.concepts);
 if(output)await writeFile(output,table);else process.stdout.write(table);
}
if(process.argv[1]&&pathToFileURL(resolve(process.argv[1])).href===import.meta.url)main().catch(error=>{process.stderr.write(String(error.message??error)+'\n');process.exitCode=1;});
