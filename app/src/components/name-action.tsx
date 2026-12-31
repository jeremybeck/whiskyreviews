'use client';
import {useLayoutEffect,useRef,useState} from 'react';
// One DOM button retains focus while its slot stays in the form. Only the
// approved long-name validation state enables the phone pin.
export function NameAction({enabled,saving}:{enabled:boolean;saving:boolean}){
 const anchor=useRef<HTMLDivElement>(null),button=useRef<HTMLButtonElement>(null);
 const [pin,setPin]=useState<number|null>(null),[height,setHeight]=useState(44);
 useLayoutEffect(()=>{
  let frame=0,active=true;
  const measure=()=>{frame=0;if(!active)return;const nav=document.querySelector('nav[aria-label="Main navigation"]'),box=anchor.current?.getBoundingClientRect();
   if(button.current)setHeight(button.current.offsetHeight);
   if(!enabled||!nav||!box||matchMedia('(min-width:1024px)').matches){setPin(null);return;}
   const top=nav.getBoundingClientRect().top;setPin(box.top<0||box.bottom>top-12?innerHeight-top:null);
  };
  const schedule=()=>{if(!frame)frame=requestAnimationFrame(measure);};
  const observer=new ResizeObserver(schedule);
  for(const el of [anchor.current,button.current,anchor.current?.closest('main'),document.querySelector('nav[aria-label="Main navigation"]')])if(el)observer.observe(el);
  window.addEventListener('scroll',schedule,true);window.addEventListener('resize',schedule);document.fonts.addEventListener('loadingdone',schedule);
  void document.fonts.ready.then(()=>{if(active)schedule();});measure();
  return()=>{active=false;cancelAnimationFrame(frame);observer.disconnect();window.removeEventListener('scroll',schedule,true);window.removeEventListener('resize',schedule);document.fonts.removeEventListener('loadingdone',schedule);};
 },[enabled]);
 return <div className="name-action-anchor" ref={anchor} style={{minHeight:height}}><div className={pin===null?'name-action':'name-action name-action-pinned'} style={pin===null?undefined:{bottom:pin}} data-name-action-pinned={pin===null?'false':'true'}><button ref={button} type="submit" className="action-button" disabled={saving} aria-busy={saving}>{saving?'Saving…':'Save name'}</button></div></div>;
}
