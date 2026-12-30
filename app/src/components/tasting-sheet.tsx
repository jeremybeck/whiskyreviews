'use client';
import {useEffect,useRef,type ReactNode} from 'react';
export function TastingSheet({title,description,children,onClose,full=false,busy=false,className=''}:{title:string;description:string;children:ReactNode;onClose:()=>void;full?:boolean;busy?:boolean;className?:string}){
 const ref=useRef<HTMLDialogElement>(null);
 useEffect(()=>{const dialog=ref.current!;const overflow=document.body.style.overflow;document.body.style.overflow='hidden';dialog.showModal();return()=>{dialog.close();document.body.style.overflow=overflow;};},[]);
 return <dialog ref={ref} className={`tasting-sheet ${full?'tasting-sheet-full':''} ${className}`} aria-label={title} aria-describedby="tasting-sheet-description" onCancel={e=>{e.preventDefault();if(!busy)onClose();}}>
  <header className="tasting-sheet-heading"><div><h1>{title}</h1><p id="tasting-sheet-description">{description}</p></div><button type="button" className="tasting-close" aria-label={`Close ${title.toLowerCase()}`} disabled={busy} onClick={onClose}>×</button></header>
  {children}
 </dialog>;
}
