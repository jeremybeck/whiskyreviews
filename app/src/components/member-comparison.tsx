import {getComparison} from '../lib/comparison-runtime';
import type {Concept,PhaseData} from '../lib/whisky-data';
import {MatchCompare} from './match-compare';
export async function MemberComparison({member,concepts,...props}:{member:string|null;concepts:Concept[]|null;bottle:PhaseData;bottleName:string;id:string}){
 try{
  const result=member&&concepts?await getComparison(member,concepts):null;
  if(result?.ok)return <MatchCompare {...props} you={result.value}/>;
 }catch{/* Only this section becomes unavailable; never expose storage errors. */}
 return <MatchCompare {...props} state="error"/>;
}
