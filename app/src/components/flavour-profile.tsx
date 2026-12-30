"use client";
// Option A + family-first breakdown, adapted from frozen design1bbd11704b4490cc80693704879816c9552ccb3b.
import { Fragment, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { FAMILIES, PHASES, type Family, type Phase, type WhiskyData } from "../lib/whisky-data";
import { calledOutFamilies, rankedFamilies, familyGroups, familyOtherNotes } from "../lib/flavour-evidence";
const titleCase = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const number = (n: number) => n.toLocaleString("en-US");
const radii = { nose:[35.5,48], palate:[23,34.5], finish:[5,22] } as const;
function cellPath(i: number, [inner,outer]: readonly [number,number]) {
  const tau=Math.PI*2,start=i/8*tau-tau/4-tau/16+.035,end=(i+1)/8*tau-tau/4-tau/16-.035;
  const point=(r:number,a:number)=>`${(r*Math.cos(a)).toFixed(3)} ${(r*Math.sin(a)).toFixed(3)}`;
  return `M ${point(outer,start)} A ${outer} ${outer} 0 0 1 ${point(outer,end)} L ${point(inner,end)} A ${inner} ${inner} 0 0 0 ${point(inner,start)} Z`;
}
export interface PrintSelection { family:Family; phase:Phase }
export function Fingerprint({data,phase="nose",selection=null,onSelect,highlight,onHover,renderFamilyLabel,size=216,names=true,showDetails=true}:{
  data:Pick<WhiskyData,"name"|"phases"|"tastingCount">;phase?:Phase;selection?:PrintSelection|null;onSelect?:(family:Family,phase:Phase)=>void;
  size?:number;names?:boolean;showDetails?:boolean;
  highlight?:Family;onHover?:(family:Family,phase:Phase)=>void;
  renderFamilyLabel?:(family:Family,style:CSSProperties)=>ReactNode;
}) {
  const actualSize=Math.max(24,Math.min(216,size)),labelled=names && actualSize>64,details=showDetails && actualSize>64;
  const pointer=(event:PointerEvent<SVGSVGElement>)=>{
    const target=event.target instanceof Element ? event.target.closest<SVGElement>("[data-cell-family]") : null;
    const family=target?.dataset.cellFamily as Family|undefined,p=target?.dataset.cellPhase as Phase|undefined;
    if(family && p)onSelect?.(family,p);
  };
  return <figure className={`whisky-print ${labelled ? "labelled-print" : "compact-print"}`}>
    <div className="print-frame" style={{width:labelled?actualSize+112:actualSize}}>
      <svg viewBox="-50 -50 100 100" width={actualSize} height={actualSize} style={{maxWidth:labelled?"calc(100% - 100px)":"100%"}} role="img" onPointerUp={onSelect && actualSize>64 ? pointer : undefined} onPointerMove={onHover ? event=>{
        if(event.pointerType!=="mouse" || !window.matchMedia("(hover: hover) and (pointer: fine)").matches)return;
        const target=event.target instanceof Element ? event.target.closest<SVGElement>("[data-cell-family]") : null;
        if(target)onHover(target.dataset.cellFamily as Family,target.dataset.cellPhase as Phase);
      } : undefined} aria-label={`Flavour fingerprint of ${data.name}. Nose outside, palate middle, finish inside. ${number(data.tastingCount)} tastings.`}>
        {PHASES.map(p=>FAMILIES.map((family,i)=>{
          const count=data.phases[p].families[family],total=data.phases[p].total,rate=total ? count/total : 0;
          const called=calledOutFamilies(data.phases[p]).includes(family),selected=(highlight ?? selection?.family)===family;
          return <path key={`${p}-${family}`} d={cellPath(i,radii[p])} data-cell-family={family} data-cell-phase={p} data-called-out={called} data-count={count} data-total={total}
            fill={(highlight ? selected : called) ? `var(--flavor-${family})` : `color-mix(in oklch,var(--foreground) ${Math.round(6+rate*30)}%,var(--background))`}
            stroke={selected||(!highlight && called) ? "var(--foreground)" : "var(--border)"} strokeWidth={selected ? 1.2 : !highlight && called ? .8 : .2}>
            <title>{`${titleCase(family)}, ${titleCase(p)}: ${number(count)} of ${number(total)} tastings${called ? ". Called out" : ""}.`}</title>
          </path>;
        }))}
        {data.tastingCount>0 && data.tastingCount<5 && <circle r="49" fill="none" stroke="var(--foreground)" strokeWidth=".6" strokeDasharray="2 2" />}
      </svg>
      {labelled && FAMILIES.map((family,i)=>!onSelect ? <span key={family} className="print-label print-display-label" style={{left:`${50+40*Math.sin(i/8*Math.PI*2)}%`,top:`${50-40*Math.cos(i/8*Math.PI*2)}%`}}>{titleCase(family)}</span> : renderFamilyLabel ? <Fragment key={family}>{renderFamilyLabel(family,{left:`${50+40*Math.sin(i/8*Math.PI*2)}%`,top:`${50-40*Math.cos(i/8*Math.PI*2)}%`})}</Fragment> : <button type="button" key={family} className="print-label" aria-label={`${titleCase(family)} fingerprint, ${titleCase(phase)}`} aria-pressed={selection?.family===family} style={{left:`${50+40*Math.sin(i/8*Math.PI*2)}%`,top:`${50-40*Math.cos(i/8*Math.PI*2)}%`} as CSSProperties} onClick={()=>onSelect?.(family,phase)}>{titleCase(family)}</button>)}
    </div>
    {details && <figcaption className="print-caption">
      <p>Outer ring nose · middle palate · inner finish. Coloured: up to three families per phase that at least a quarter of tastings mention. Tap a family for its counts.</p>
      <dl className="print-totals">{PHASES.map(p=><div key={p}><dt>{titleCase(p)}</dt><dd>{number(data.phases[p].total)} tastings</dd></div>)}</dl>
      {selection && <p role="status" className="print-selection">{titleCase(selection.family)} · {titleCase(selection.phase)}: <strong>{number(data.phases[selection.phase].families[selection.family])} of {number(data.phases[selection.phase].total)}</strong> tastings. {data.phases[selection.phase].families[selection.family]>0 ? "Family breakdown opened below." : `Not mentioned on the ${selection.phase}.`}</p>}
    </figcaption>}
  </figure>;
}
export const familyButtonId=(phase:Phase,family:Family)=>`breakdown-${phase}-${family}`;
function MentionBar({count,total}:{count:number;total:number}) {
  return <span className="mention-track" data-mention-bar aria-hidden="true"><span style={{width:`${total ? count/total*100 : 0}%`}} /></span>;
}
export function FamilyBreakdown({data,phase,open,selection,onPhaseChange,onOpenChange}:{data:WhiskyData;phase:Phase;open:Family|null;selection?:PrintSelection|null;onPhaseChange:(p:Phase)=>void;onOpenChange:(f:Family|null)=>void}) {
  const evidence=data.phases[phase],early=evidence.total>0&&evidence.total<5;
  const ranked=rankedFamilies(evidence).filter(f=>evidence.families[f]>0),zero=FAMILIES.filter(f=>evidence.families[f]===0);
  return <section aria-labelledby="inside-title" className="whisky-section family-breakdown">
    <h2 id="inside-title">Inside the glass</h2>
    <div className="phase-tabs" role="group" aria-label="Family breakdown phase">{PHASES.map(p=><button type="button" key={p} aria-pressed={phase===p} onClick={()=>onPhaseChange(p)}>{titleCase(p)}</button>)}</div>
    <p className="evidence-base" data-testid="phase-base">{early ? `Early read: ${number(evidence.total)} tastings` : `${number(evidence.total)} tastings describe the ${phase}.`}</p>
    {!ranked.length && <p className="subtle">No flavour mentions on the {phase} yet.</p>}
    {selection && <p role="status" className="print-selection breakdown-selection">{titleCase(selection.family)} · {titleCase(selection.phase)}: <strong>{number(data.phases[selection.phase].families[selection.family])} of {number(data.phases[selection.phase].total)}</strong> tastings. {data.phases[selection.phase].families[selection.family]>0 ? "Family breakdown opened below." : `Not mentioned on the ${selection.phase}.`} <a href="#whisky-fingerprint" onClick={()=>document.getElementById("whisky-fingerprint")?.focus()}>Back to fingerprint</a></p>}
    <div className="family-rows">{ranked.map(family=>{
      const expanded=open===family,buttonId=familyButtonId(phase,family),panelId=`${buttonId}-panel`,groups=familyGroups(evidence,family),other=familyOtherNotes(evidence,family);
      return <div key={family} data-family-row={family} className="family-row">
        <h3><button type="button" className="family-trigger" id={buttonId} aria-expanded={expanded} aria-controls={panelId} onClick={()=>onOpenChange(expanded ? null : family)}>
          <span className="family-heading"><span className="family-title"><span className="family-dot" aria-hidden="true" style={{background:`var(--flavor-${family})`}} />{titleCase(family)}</span><span className="number">{number(evidence.families[family])} of {number(evidence.total)} tastings</span>{!early && <MentionBar count={evidence.families[family]} total={evidence.total} />}</span>
          <span aria-hidden="true">{expanded ? "×" : "+"}</span>
        </button></h3>
        <div id={panelId} hidden={!expanded} role="region" aria-labelledby={buttonId} className="family-panel">
          {groups.length ? <ul className="subfamily-groups">{groups.map(group=><li key={group.id} data-concept={group.id}>
            <div className="subfamily-heading"><h4>{group.label}</h4><span className="number">{number(group.count)} of {number(evidence.total)}</span></div>
            {!early && <MentionBar count={group.count} total={evidence.total} />}
            <ul className="descriptor-tags" aria-label={`${group.label} notes`}>{group.tags.map(tag=><li key={tag.id} data-concept={tag.id}>{tag.label.toLowerCase()} <span className="number">{number(tag.count)} of {number(evidence.total)}</span></li>)}</ul>
          </li>)}</ul> : !other.length ? <p className="subtle">No detailed notes recorded in this family yet.</p> : null}
          {other.map(note=><p key={note.id} data-concept={note.id}>{note.label}{" · "}<span className="number">{number(note.count)} of {number(evidence.total)}</span></p>)}
        </div>
      </div>;
    })}</div>
    {!!zero.length && <p className="subtle zero-families">Not mentioned on the {phase}: {zero.map(titleCase).join(", ")}.</p>}
    {evidence.notes.some(n=>n.family===null) && <details className="other-observations"><summary>Other observations · kept separate from the eight families</summary><ul>{evidence.notes.filter(n=>n.family===null).map(n=><li key={n.id}>{n.label} <span className="number">{number(n.count)} of {number(evidence.total)}</span></li>)}</ul></details>}
    <p className="subtle">One tasting can mention more than one note.</p>
    <p className="subtle">{number(data.tastingCount)} tastings form this fingerprint. Each phase has its own reading.</p>
  </section>;
}
