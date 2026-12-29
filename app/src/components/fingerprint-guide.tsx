"use client";
// Adapted from frozen design a89a1ec327324e51c1fdbb01ec0de85ae2d30e4f.
// No Base UI dependency in this app: use a nonmodal, labelled inline dialog.
import { useEffect, useId, useRef, useState, type PointerEvent } from "react";
import Link from "next/link";
import { Fingerprint } from "./flavour-profile";
import { guideSample } from "../lib/fingerprint-guide";
import families from "../lib/fingerprint-families.json";
import type { Family, Phase } from "../lib/whisky-data";
const steps=[
  {title:"Eight families",copy:"Each slice is a flavour family. Tap a slice or its name to meet the family."},
  {title:"Three rings",copy:"Nose outside. Palate in the middle. Finish at the core."},
  {title:"Coloured means called out",copy:"Up to three families in each phase get colour when at least a quarter of tastings mention them. The rest stay grey."},
];
export function FingerprintGuide({returnTo}:{returnTo:string}) {
  const id=useId(),root=useRef<HTMLDivElement>(null),dialog=useRef<HTMLDivElement>(null),printColumn=useRef<HTMLElement>(null);
  const hoverTimer=useRef<ReturnType<typeof setTimeout>|null>(null);
  const [step,setStep]=useState(0),[phase,setPhase]=useState<Phase>("nose"),[family,setFamily]=useState<Family|null>(null);
  const [pinned,setPinned]=useState(false);
  const focusDialog=useRef(false);
  const cancelHover=()=>{if(hoverTimer.current)clearTimeout(hoverTimer.current);hoverTimer.current=null;};
  const close=(restore=false)=>{
    cancelHover();setPinned(false);setFamily(null);
    if(restore && family)document.getElementById(`${id}-${family}`)?.focus({preventScroll:true});
  };
  useEffect(()=>{
    if(!family)return;
    if(focusDialog.current){dialog.current?.focus({preventScroll:true});focusDialog.current=false;}
    // Finish the initiating pointer/click sequence before moving the print.
    let cancelled=false,frame=0;
    const desktop=window.matchMedia("(min-width: 1024px)").matches;
    if(!desktop || pinned)void document.fonts.ready.then(()=>{
      if(!cancelled)frame=requestAnimationFrame(()=>{
        if(desktop)dialog.current?.scrollIntoView({block:"nearest",behavior:"instant"});
        else printColumn.current?.scrollIntoView({block:"start",behavior:"instant"});
      });
    });
    const outside=(e:globalThis.PointerEvent)=>{if(e.target instanceof Node && !root.current?.contains(e.target)){cancelHover();setPinned(false);setFamily(null);}};
    const escape=(e:KeyboardEvent)=>{if(e.key==="Escape"){e.preventDefault();cancelHover();setPinned(false);setFamily(null);document.getElementById(`${id}-${family}`)?.focus({preventScroll:true});}};
    document.addEventListener("pointerdown",outside);document.addEventListener("keydown",escape);
    return ()=>{cancelled=true;cancelAnimationFrame(frame);document.removeEventListener("pointerdown",outside);document.removeEventListener("keydown",escape);};
  },[family,id,pinned]);
  useEffect(()=>()=>{if(hoverTimer.current)clearTimeout(hoverTimer.current);},[]);
  const choose=(f:Family,p:Phase,keyboard=false)=>{
    cancelHover();const opening=family!==f || !pinned;
    focusDialog.current=keyboard && opening;setPhase(p);setFamily(opening?f:null);setPinned(opening);
  };
  const hover=(f:Family,p:Phase)=>{if(pinned)return;cancelHover();hoverTimer.current=setTimeout(()=>{setPhase(p);setFamily(f);},180);};
  const pointerHover=(e:PointerEvent,f:Family)=>{if(e.pointerType==="mouse" && window.matchMedia("(hover: hover) and (pointer: fine)").matches)hover(f,phase);};
  const content=family ? families[family] : null;
  return <main className="guide-shell">
    <p className="eyebrow">A guide to the glass</p>
    <header className="guide-heading"><h1>How to read a fingerprint</h1><p>Every whisky gets one. Here&apos;s how to read it.</p></header>
    <div className="guide-layout">
      <section ref={printColumn} aria-label="Sample fingerprint" className="guide-print-column">
        <p className="guide-sample-label">SAMPLE DATA · ILLUSTRATIVE NUMBERS</p>
        <p className="subtle">A sample whisky · 104 tastings per phase</p>
        <div ref={root} className="guide-print-and-dialog" onPointerEnter={cancelHover} onPointerLeave={e=>{
          if(!pinned && e.pointerType==="mouse" && window.matchMedia("(hover: hover) and (pointer: fine)").matches){cancelHover();hoverTimer.current=setTimeout(()=>setFamily(null),180);}
        }}>
          <div className="guide-lesson-print" data-teaching={step} data-isolating={!!family}>
            <Fingerprint data={guideSample} phase={phase} selection={null} highlight={family??undefined} onSelect={choose} onHover={hover}
              renderFamilyLabel={(f,style)=><button type="button" id={`${id}-${f}`} style={style} className="print-label" aria-label={`Learn about ${families[f].name}`} aria-expanded={family===f} aria-controls={family===f?`${id}-dialog`:undefined} aria-haspopup="dialog" onPointerEnter={e=>pointerHover(e,f)} onClick={e=>choose(f,phase,e.detail===0)}>{families[f].name}</button>} />
          </div>
          {content && family && <div ref={dialog} id={`${id}-dialog`} role="dialog" aria-modal="false" aria-labelledby={`${id}-title`} aria-describedby={`${id}-description`} tabIndex={-1} className="guide-family-dialog" onPointerEnter={cancelHover}>
            <header><h2 id={`${id}-title`}>{content.name}</h2><button type="button" aria-label={`Close ${content.name} family`} onClick={()=>close(true)}>×</button></header>
            <p className="number">In this sample: nose {guideSample.phases.nose.families[family]} · palate {guideSample.phases.palate.families[family]} · finish {guideSample.phases.finish.families[family]} of 104 tastings</p>
            <p><strong>Includes:</strong> {content.includes.join(" · ")}</p>
            <p><strong>For example:</strong> {content.examples.join(" · ")}</p>
            <p><strong>Comes from:</strong> {content.origins.join("; ")}</p>
            <p id={`${id}-description`} className="subtle">Can show up on the nose, palate or finish.</p>
          </div>}
        </div>
        <p role="status" className="subtle guide-status">{family ? `${families[family].name} highlighted across all three rings.` : step===0 ? "Follow a slice through all three rings." : step===1 ? "Highlighted: the outer ring, for the nose." : "Highlighted: the called-out cells. Grey cells still belong to a family."}</p>
      </section>
      <div className="guide-lessons">
        <ol aria-label="Read the fingerprint">{steps.map((item,index)=><li key={item.title}><button type="button" className="guide-step" aria-pressed={step===index} onClick={()=>{cancelHover();setStep(index);setPinned(false);setFamily(null);}}><span aria-hidden="true" className="number">0{index+1}</span><span><span className="guide-step-title">{item.title}</span><span>{item.copy}</span></span></button></li>)}</ol>
        <Link className="action-button guide-done" href={returnTo}>Got it</Link>
        <p className="subtle">Find this guide again from any whisky.</p>
      </div>
    </div>
  </main>;
}
