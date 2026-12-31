import type {Pool} from 'pg';
import {ownPrint,transaction} from './tasting-store.ts';
import type {MentionSnapshot} from './member-print.ts';
export interface NotebookIdentity {snapshot:MentionSnapshot;ratedCount:number}
export async function readNotebookIdentity(pool:Pool,member:string){
 return transaction(pool,false,async c=>{
  const meta=(await c.query('SELECT ontology FROM catalog_meta WHERE singleton=true')).rows[0];
  const snapshot=await ownPrint(c,member,meta?.ontology?.concepts??[]);
  const ratedCount=Number((await c.query('SELECT count(*) AS n FROM tasting WHERE member_google_id=$1 AND rating IS NOT NULL',[member])).rows[0].n);
  return {snapshot,ratedCount};
 });
}
