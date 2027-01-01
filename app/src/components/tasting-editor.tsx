'use client';
import {useEffect,useRef,useState} from 'react';
import type {TastingReveal} from '../lib/member-print';
import {TastingSheet} from './tasting-sheet';
import {encodeTastingDraft,restoreTastingDraft,tastingDraftKey} from '../lib/tasting-draft';
import {TastingPicker} from './tasting-picker';
import {draftFromContext,TASTING_COPY,type TastingInput,type TastingContext,type TastingErrorCode} from '../lib/tasting-contract';
export function TastingEditor({context,onClose,onSaved,fromWishlist=false}:{context:TastingContext;fromWishlist?:boolean;onClose:()=>void;onSaved:(id:string,deleted:boolean,reveal?:TastingReveal)=>void}){
 const [draft,setDraft]=useState<TastingInput>(()=>draftFromContext(context));
 const [loaded,setLoaded]=useState(false),[stored,setStored]=useState(false),[restored,setRestored]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState<TastingErrorCode|null>(null),[confirm,setConfirm]=useState(false);
 const pending=useRef(false),confirmRef=useRef<HTMLDialogElement>(null),keepRef=useRef<HTMLButtonElement>(null);
 const draftKey=tastingDraftKey(context.memberKey,context.expressionId);
 useEffect(()=>{try{const raw=localStorage.getItem(draftKey);if(raw){const value=restoreTastingDraft(raw,context);if(value){setDraft(value);setRestored(true);setStored(true);}else localStorage.removeItem(draftKey);}}catch{}setLoaded(true);},[draftKey,context]);
 const persist=(value:TastingInput,reason:'edit'|'failed-save')=>{try{localStorage.setItem(draftKey,encodeTastingDraft(value,reason));setStored(true);}catch{setStored(false);}};
 const updateDraft=(value:TastingInput)=>{if(!loaded||JSON.stringify(value)===JSON.stringify(draft))return;setDraft(value);persist(value,'edit');};
 useEffect(()=>{if(confirm){confirmRef.current?.showModal();keepRef.current?.focus();}else confirmRef.current?.close();},[confirm]);
 const write=async(deleted=false)=>{
  if(pending.current)return;pending.current=true;setBusy(true);setError(null);const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
  try{const response=await fetch('/api/tastings',{method:deleted?'DELETE':'POST',signal:controller.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify(deleted?{expressionId:context.expressionId}:draft)});const result=await response.json();
   if(!response.ok||!result.ok){if(!deleted)persist(draft,'failed-save');setError(result.error??'UNAVAILABLE');return;}
   try{localStorage.removeItem(draftKey);}catch{}onSaved(context.expressionId,deleted,deleted?undefined:result.value.reveal);
  }catch{if(!deleted)persist(draft,'failed-save');setError('UNAVAILABLE');}finally{clearTimeout(timeout);pending.current=false;setBusy(false);}
 };
 const whole=Math.floor(draft.rating),half=draft.rating%1!==0;
 const choose=(point:number)=>updateDraft({...draft,rating:Math.min(10,point+(half?.5:0))});
 return <TastingSheet full title={context.own?'Edit your tasting':'Write a tasting'} description={context.name} onClose={onClose} busy={busy}>
  <form className="tasting-editor" onSubmit={event=>{event.preventDefault();void write();}}>
   {error&&<p role="alert" className="tasting-error">{error==='CATALOG_CHANGED'?'The catalog changed. Close and reopen this editor, then check your restored draft.':error==='UNKNOWN_CONCEPT'?'A picked flavour is no longer available. Remove it before saving.':error==='RELEASE_MISMATCH'?'Choose a release from this bottle, or Not sure.':error==='RATE_LIMITED'?(stored?'Too many attempts. Your draft is kept; wait a minute and try again.':'Too many attempts. Keep this page open and try again in a minute.'):stored?TASTING_COPY.failed:'Couldn’t save your tasting. Keep this page open to retain your draft.'}</p>}
   <div className="tasting-sheet-body">
    {fromWishlist&&<p className="subtle">Saving this tasting removes it from your wishlist and adds it to My tastings.</p>}
    {restored&&<p role="status" className="subtle">Restored a draft kept on this device.</p>}
    {!!context.releases.length&&<label className="tasting-release">Which release? <span className="subtle">(optional)</span><select value={draft.releaseId??''} disabled={busy} onChange={e=>updateDraft({...draft,releaseId:e.target.value||null})}><option value="">Not sure</option>{draft.releaseId&&!context.releases.some(r=>r.id===draft.releaseId)&&<option value={draft.releaseId}>Previously selected release</option>}{context.releases.map(r=><option key={r.id} value={r.id}>{r.label}</option>)}</select></label>}
    <fieldset className="tasting-rating" disabled={busy}><legend>{context.own?'Edit your rating':'Your rating'}</legend><p className="tasting-rating-value" aria-live="polite" aria-atomic="true">{draft.rating?draft.rating.toFixed(1):'—'}<span> /10</span></p>
     <div role="radiogroup" aria-label="Whole points out of 10" className="tasting-rating-grid" onKeyDown={e=>{
      if(!['ArrowRight','ArrowDown','ArrowLeft','ArrowUp','Home','End'].includes(e.key))return;e.preventDefault();const next=e.key==='Home'?1:e.key==='End'?10:(((whole||1)-1+(e.key==='ArrowRight'||e.key==='ArrowDown'?1:9))%10)+1;choose(next);e.currentTarget.querySelector<HTMLButtonElement>(`[data-rating="${next}"]`)?.focus();
     }}>{Array.from({length:10},(_,i)=>i+1).map(point=><button type="button" role="radio" aria-checked={whole===point} data-rating={point} tabIndex={whole===point||(!whole&&point===1)?0:-1} key={point} disabled={busy} onClick={()=>choose(point)}>{point}</button>)}</div>
     <div className="tasting-rating-actions"><button type="button" className="tasting-chip" aria-pressed={half} disabled={busy||!draft.rating||whole===10} onClick={()=>updateDraft({...draft,rating:whole+(half?0:.5)})}>+ half a point</button>{!!draft.rating&&<button className="tasting-quiet" type="button" disabled={busy} onClick={()=>updateDraft({...draft,rating:0})}>Clear rating</button>}</div>
    </fieldset>
    <TastingPicker value={draft} onChange={updateDraft} concepts={context.concepts} disabled={busy}/>
   </div>
   <footer className="tasting-save"><p>{TASTING_COPY.privacy(context.displayName)}</p><button className="action-button" type="submit" disabled={!loaded||busy||!draft.rating} aria-busy={busy}>{busy?'Saving tasting…':error?'Try again':context.own?'Save changes':'Save tasting'}</button>{context.own&&<button className="tasting-delete" type="button" disabled={busy} onClick={()=>setConfirm(true)}>Delete this tasting</button>}</footer>
  </form>
  <dialog ref={confirmRef} className="tasting-delete-dialog" aria-labelledby="delete-tasting-title" aria-describedby="delete-tasting-description" onCancel={e=>{e.preventDefault();if(!busy)setConfirm(false);}}>
   <h2 id="delete-tasting-title">Delete your tasting of {context.name}?</h2><p id="delete-tasting-description">{TASTING_COPY.deletion}</p>{error&&<p role="alert">Couldn’t delete your tasting. Please try again.</p>}
   <div><button className="action-button tasting-delete-confirm" type="button" disabled={busy} onClick={()=>void write(true)}>{busy?'Deleting…':'Delete'}</button><button ref={keepRef} type="button" className="tasting-quiet" disabled={busy} onClick={()=>setConfirm(false)}>Keep it</button></div>
  </dialog>
 </TastingSheet>;
}
