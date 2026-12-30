'use client';
import {useLayoutEffect,useRef,useState} from 'react';
export function TastingPageAction({caption,label,onClick,disabled=false}:{caption?:string;label:string;onClick:()=>void;disabled?:boolean}){
 const anchor=useRef<HTMLDivElement>(null),[pin,setPin]=useState<{bottom:number}|null>(null),[readyFor,setReadyFor]=useState<string|null>(null);
 const layoutKey=`${caption??''}:${label}`;
 useLayoutEffect(()=>{
  let frame=0,settleFrame=0,generation=0,active=true,fontsSettled=false;
  const measure=()=>{frame=0;if(!active||!fontsSettled)return;
   const nav=Array.from(document.querySelectorAll<HTMLElement>('nav[aria-label="Main navigation"]')).find(el=>el.getBoundingClientRect().height>0),box=anchor.current?.getBoundingClientRect();
   if(!box||!nav||matchMedia('(min-width: 1024px)').matches){setPin(null);setReadyFor(layoutKey);return;}
   const navTop=nav.getBoundingClientRect().top,hidden=box.top<0||box.bottom>navTop-12,bottom=innerHeight-navTop;
   setPin(current=>hidden?current?.bottom===bottom?current:{bottom}:null);setReadyFor(layoutKey);
  };
  const schedule=()=>{if(active&&fontsSettled&&!frame)frame=requestAnimationFrame(measure);};
  const settle=()=>{const version=++generation;fontsSettled=false;
   const area=anchor.current?.closest('header')??anchor.current?.closest('main');
   const fonts=new Set(Array.from(area?.querySelectorAll('h1,h2,p,span,button,input')??[]).filter(el=>el.getBoundingClientRect().height>0).map(el=>getComputedStyle(el).font).filter(Boolean));
   void Promise.all(Array.from(fonts,font=>document.fonts.load(font).catch(()=>[]))).then(()=>document.fonts.ready).then(()=>{if(!active||version!==generation)return;cancelAnimationFrame(settleFrame);settleFrame=requestAnimationFrame(()=>{settleFrame=requestAnimationFrame(()=>{if(!active||version!==generation)return;fontsSettled=true;measure();});});});
  };
  const loading=()=>{fontsSettled=false;setReadyFor(null);},observer=new ResizeObserver(schedule);
  if(anchor.current){observer.observe(anchor.current);const header=anchor.current.closest('header'),main=anchor.current.closest('main');if(header)observer.observe(header);if(main)observer.observe(main);}
  document.querySelectorAll('nav[aria-label="Main navigation"]').forEach(nav=>observer.observe(nav));
  document.fonts.addEventListener('loading',loading);document.fonts.addEventListener('loadingdone',settle);document.fonts.addEventListener('loadingerror',settle);
  window.addEventListener('scroll',schedule,true);window.addEventListener('resize',schedule);settle();
  return()=>{active=false;generation++;cancelAnimationFrame(frame);cancelAnimationFrame(settleFrame);observer.disconnect();window.removeEventListener('scroll',schedule,true);window.removeEventListener('resize',schedule);document.fonts.removeEventListener('loading',loading);document.fonts.removeEventListener('loadingdone',settle);document.fonts.removeEventListener('loadingerror',settle);};
 },[layoutKey]);
 return <div ref={anchor} className="tasting-action-anchor" style={{height:48+(caption?24:0)}} data-page-action-anchor data-page-action-ready={readyFor===layoutKey?'true':'false'} aria-busy={readyFor!==layoutKey}>
  <div className={`tasting-action-surface ${pin?'tasting-action-pinned':''}`} data-page-action-pinned={pin?'true':'false'} style={{...(pin?{bottom:pin.bottom}:{}),visibility:readyFor===layoutKey?'visible':'hidden'}}>
   {caption&&<p>{caption}</p>}<button className="action-button" type="button" disabled={disabled} onClick={onClick}>{label}</button>
  </div>
 </div>;
}
