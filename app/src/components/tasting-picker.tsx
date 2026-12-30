'use client';
import {useId,useState,type KeyboardEvent} from 'react';
import {FAMILIES,PHASES,type Phase,type Family,type Concept} from '../lib/whisky-data';
import {choiceLabel,MAX_WORDS_PER_PHASE,type TastingInput} from '../lib/tasting-contract';
const title=(s:string)=>s[0].toUpperCase()+s.slice(1);
export function tabKeys(event:KeyboardEvent<HTMLElement>,values:readonly string[],current:string,select:(value:string)=>void){
 if(!['ArrowRight','ArrowLeft','Home','End'].includes(event.key))return;event.preventDefault();
 const index=values.indexOf(current),next=event.key==='Home'?0:event.key==='End'?values.length-1:(index+(event.key==='ArrowRight'?1:values.length-1))%values.length;
 select(values[next]);event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
}
export function TastingPicker({value,concepts,onChange,disabled}:{value:TastingInput;concepts:Concept[];onChange:(v:TastingInput)=>void;disabled:boolean}){
 const [phase,setPhase]=useState<Phase>('nose'),[family,setFamily]=useState<Family>('fruity'),[query,setQuery]=useState('');const id=useId();
 const choices=concepts.filter(c=>['subfamily','descriptor','other'].includes(c.level));
 const byId=new Map(concepts.map(c=>[c.concept_id,c]));
 const path=(c:Concept)=>{const parts:string[]=[];let parent=c.parent_id;for(let i=0;parent&&i<64;i++){const p=byId.get(parent);if(!p)break;parts.unshift(p.label);parent=p.parent_id;}return parts.join(' › ');};
 const picks=value.picks[phase],matches=choices.filter(c=>`${choiceLabel(c)} ${path(c)}`.toLowerCase().includes(query.trim().toLowerCase()));
 const update=(ids:string[])=>onChange({...value,picks:{...value.picks,[phase]:ids}});
 const chip=(c:Concept,search=false)=><button key={c.concept_id} type="button" className="tasting-chip" aria-pressed={picks.includes(c.concept_id)} disabled={disabled||picks.length>=6&&!picks.includes(c.concept_id)} onClick={()=>update(picks.includes(c.concept_id)?picks.filter(x=>x!==c.concept_id):[...picks,c.concept_id])}>
  <span className="family-dot" aria-hidden="true" style={{background:c.family?`var(--flavor-${c.family})`:'var(--muted-foreground)'}}/><span>{choiceLabel(c)}{search&&<small> · {path(c)}</small>}</span></button>;
 return <section className="tasting-picker" aria-label="Choose flavours"><h2>What do you taste?</h2>
  <label htmlFor={`${id}-search`}>Find a flavour</label><div className="tasting-search"><input id={`${id}-search`} value={query} disabled={disabled} placeholder="A flavour, family or group…" onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if(e.key==='Enter')e.preventDefault();}}/>{query&&<button type="button" aria-label="Clear flavour search" disabled={disabled} onClick={()=>setQuery('')}>×</button>}</div>
  <div className="tasting-tabs" role="tablist" aria-label="Tasting phase" onKeyDown={e=>tabKeys(e,PHASES,phase,p=>setPhase(p as Phase))}>{PHASES.map(p=><button key={p} type="button" role="tab" id={`${id}-${p}-tab`} aria-controls={`${id}-phase-panel`} aria-selected={phase===p} tabIndex={phase===p?0:-1} disabled={disabled} onClick={()=>setPhase(p)}>{title(p)} <span className="number">{value.picks[p].length}</span></button>)}</div>
  <div role="tabpanel" id={`${id}-phase-panel`} aria-labelledby={`${id}-${phase}-tab`} className="tasting-phase-panel">
   <div role="group" aria-label={`${title(phase)} picks so far`}><div className="tasting-picks-heading"><h3>Your picks so far</h3><span className="number">{picks.length} of 6</span></div><div className="tasting-chips">{picks.map(pick=><button className="tasting-chip" key={pick} type="button" disabled={disabled} aria-label={`Remove ${byId.get(pick)?choiceLabel(byId.get(pick)!):'unavailable flavour'} from ${title(phase)}`} onClick={()=>update(picks.filter(x=>x!==pick))}>{byId.get(pick)?choiceLabel(byId.get(pick)!):'Unavailable flavour'} <span aria-hidden="true">×</span></button>)}</div>{picks.length>=6&&<p role="status" className="subtle">6 of 6 picked. Remove one to add another.</p>}</div>
   {query.trim()&&<div>{matches.length?<div className="tasting-chips" aria-label="Flavour search results">{matches.map(c=>chip(c,true))}</div>:<p role="status">No flavour called ‘{query}’. Try a family below, or write it in your words.</p>}</div>}
   {(!query.trim()||!matches.length)&&<>
    <div role="tablist" aria-label={`${title(phase)} flavour family`} className="tasting-families" onKeyDown={e=>tabKeys(e,FAMILIES,family,f=>setFamily(f as Family))}>{FAMILIES.map(f=><button key={f} type="button" role="tab" aria-selected={family===f} aria-controls={`${id}-family-panel`} id={`${id}-${f}-tab`} tabIndex={family===f?0:-1} disabled={disabled} style={family===f?{background:`color-mix(in oklch,var(--flavor-${f}) 28%,var(--background))`}:undefined} onClick={()=>{setFamily(f);setQuery('');}}>{title(f)}{picks.some(p=>byId.get(p)?.family===f)&&` ${picks.filter(p=>byId.get(p)?.family===f).length}`}</button>)}</div>
    <div role="tabpanel" aria-labelledby={`${id}-${family}-tab`} id={`${id}-family-panel`}>
     <div className="tasting-chips">{choices.filter(c=>c.level==='other'&&c.family===null).map(c=>chip(c))}</div>
     {choices.filter(c=>c.family===family&&c.level==='subfamily').map(group=><fieldset key={group.concept_id} disabled={disabled}><legend>{group.label}</legend><div className="tasting-chips">{chip(group)}{choices.filter(c=>c.parent_id===group.concept_id&&c.level==='descriptor').map(c=>chip(c))}</div></fieldset>)}
     <div className="tasting-chips">{choices.filter(c=>c.level==='other'&&c.family===family).map(c=>chip(c))}</div>
    </div>
   </>}
   <label htmlFor={`${id}-words`}>{title(phase)}, in your words <span className="subtle">(optional)</span></label><textarea id={`${id}-words`} disabled={disabled} maxLength={MAX_WORDS_PER_PHASE} value={value.words[phase]} placeholder="Anything else in the glass?" onChange={e=>onChange({...value,words:{...value.words,[phase]:e.target.value}})}/><p className="subtle">{value.words[phase].length} / {MAX_WORDS_PER_PHASE} characters</p>
  </div>
 </section>;
}
