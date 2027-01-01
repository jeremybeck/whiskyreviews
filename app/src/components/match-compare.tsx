'use client';
import {Fragment,type CSSProperties} from 'react';
import {FAMILIES,type Family,type PhaseData} from '../lib/whisky-data';
import {compareFamilies,comparisonPhaseLabel,emptyComparison,familyLabel,type ComparisonCounts} from '../lib/bottle-comparison';
import {useTastingActions} from './tasting-provider';
const number=(n:number)=>n.toLocaleString('en-US');
export function MatchCompare({you,bottle,bottleName,id,state='ready'}:{you?:ComparisonCounts;bottle:PhaseData;bottleName:string;id:string;state?:'ready'|'loading'|'error'}){
 const openTasting=useTastingActions(),member=you??emptyComparison(),comparison=compareFamilies(member,{total:bottle.total,counts:bottle.families});
 const words=(leaders:Family[],tied:boolean)=>leaders.map((f,i)=><Fragment key={f}>{i===0?'':i===leaders.length-1?' and ':', '}<span className="compare-family-word" style={{'--compare-family':`var(--flavor-${f})`} as CSSProperties}>{tied?familyLabel(f):f}</span></Fragment>);
 return <section className="match-compare" aria-label={`You and ${bottleName}`}>
  <h2>You and this bottle</h2>
  {state==='loading'?<div role="status" aria-label="Loading taste comparison"><div className="compare-skeleton" aria-hidden="true"/><span className="sr-only">Loading taste comparison</span></div>:state==='error'?<div role="alert"><p>Couldn’t load taste comparison.</p><button type="button" className="original-link compare-retry" onClick={()=>window.location.reload()}>Try again</button></div>:comparison.state==='empty'?<>
   <p className="compare-empty">Rate a few tastings to see how this bottle compares with your taste.</p>
   <button type="button" className="tasting-link compare-write" aria-label="Write a tasting to compare with this bottle" onClick={()=>openTasting(id)}>Write a tasting</button>
  </>:<>
   <p className="compare-verdict">{comparison.same?<>You both lean {words(comparison.yours,comparison.tied)}.</>:<>You lean {words(comparison.yours,comparison.tied)}; this bottle leans {words(comparison.theirs,comparison.tied)}.</>}</p>
   <p className="compare-caption">{comparison.early&&<>{comparison.early} · </>}{comparisonPhaseLabel()} · Each side’s most-mentioned {comparison.tied?'families':'family'}. Counts below are mentions out of tastings describing this phase.</p>
   <div className="compare-legend" aria-hidden="true"><span><i className="compare-you-dot"/>You</span><span><i className="compare-bottle-ring"/>{bottleName}</span></div>
   <ul>{FAMILIES.map(f=>{const a=member.counts[f]/member.total,b=bottle.families[f]/bottle.total;return <li key={f} style={{'--compare-family':`var(--flavor-${f})`} as CSSProperties}>
    <div className="compare-row-label"><span><i className="compare-family-dot" aria-hidden="true"/>{familyLabel(f)}</span><span className="compare-counts">You {number(member.counts[f])}/{number(member.total)} · bottle {number(bottle.families[f])}/{number(bottle.total)}</span></div>
    <span className="compare-track" aria-hidden="true"><span className="compare-baseline"/><span className="compare-gap" style={{left:`${Math.min(a,b)*100}%`,width:`${Math.abs(a-b)*100}%`}}/><i className="compare-bottle-ring" style={{left:`${b*100}%`}}/><i className="compare-you-dot" style={{left:`${a*100}%`,marginTop:Math.abs(a-b)<.025?-3:0}}/></span>
   </li>;})}</ul>
  </>}
 </section>;
}
