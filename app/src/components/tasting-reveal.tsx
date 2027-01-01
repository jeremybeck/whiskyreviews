'use client';
import {useEffect,useRef,type CSSProperties} from 'react';
import {Fingerprint} from './flavour-profile';
import Link from 'next/link';
import {FAMILIES} from '../lib/whisky-data';
import {printChanges,printData,meanMentionPercent,type TastingReveal as Reveal} from '../lib/member-print';
export function TastingReveal({value,name,onClose,actionLabel='Back to the whisky',onForYou}:{value:Reveal;name:string;onClose:()=>void;actionLabel?:string;onForYou:()=>void}){
 const heading=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{window.scrollTo(0,0);heading.current?.focus();},[]);
 const first=value.before.total===0,count=value.after.total,changes=printChanges(value);
 const top=[...FAMILIES].sort((a,b)=>meanMentionPercent(value.after,b)-meanMentionPercent(value.after,a)||FAMILIES.indexOf(a)-FAMILIES.indexOf(b))[0];
 return <main className="tasting-reveal" aria-labelledby="reveal-title" aria-describedby="reveal-saved" onKeyDown={event=>{if(event.key==='Escape'){event.preventDefault();onClose();}}}>
  <div className="reveal-content">
   <header><p className="eyebrow">Tasting saved</p><h1 id="reveal-title" ref={heading} tabIndex={-1}>{first?'Your print starts here.':'Your taste just moved.'}</h1><p id="reveal-saved" className="subtle">{name} is in your notebook.</p></header>
   <div className="reveal-print" style={{'--reveal-family':`var(--flavor-${top})`} as CSSProperties}><Fingerprint data={printData(value.after)} showDetails={false}/></div>
   <p className="reveal-count subtle">{count<5?'Early read · ':''}{count.toLocaleString('en-US')} {count===1?'tasting':'tastings'}</p>
   {!first&&<section aria-labelledby="reveal-changes" className="reveal-changes"><h2 id="reveal-changes">What changed</h2><p className="subtle">How often each family comes up in your tastings, across nose, palate and finish.</p>
    {changes.length?<ul>{changes.map(row=><li key={row.family} data-change-family={row.family}><span className="reveal-family"><span aria-hidden="true" className="family-dot" style={{background:`var(--flavor-${row.family})`}}/>{row.family[0].toUpperCase()+row.family.slice(1)}</span>{' '}<span className="number">{row.before}% → {row.after}%</span> of your tastings <span className="number subtle">({row.change>0?'+':'−'}{Math.abs(row.change)} points)</span></li>)}</ul>:<p className="subtle">Your shape held steady. No family mention rate moved by a whole point.</p>}
   </section>}
   <div className="reveal-actions"><Link className="action-button reveal-for-you" href="/for-you" onClick={onForYou}>Show me what’s new</Link>
   <button type="button" className="catalog-quiet-button" onClick={onClose}>{actionLabel}</button></div>
  </div>
 </main>;
}
