'use client';
import {useEffect,useRef,useState} from 'react';
import type {ShelfFlags} from '../lib/shelf-contract';
export function ShelfControls({id}:{id:string}){
 const generation=useRef(0);
 const [value,setValue]=useState<ShelfFlags|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(false),[retry,setRetry]=useState(0);
 useEffect(()=>{const gen=++generation.current;setBusy(false);const abort=new AbortController();let disposed=false;const timer=setTimeout(()=>abort.abort(),10000);setValue(null);setError(false);void fetch(`/api/shelf?expression=${encodeURIComponent(id)}`,{signal:abort.signal,cache:'no-store'}).then(r=>r.json()).then(r=>{if(!disposed&&gen===generation.current){if(r.ok)setValue(r.value);else setError(true);}}).catch(()=>{if(!disposed&&gen===generation.current)setError(true);}).finally(()=>clearTimeout(timer));return()=>{disposed=true;generation.current++;clearTimeout(timer);abort.abort();};},[id,retry]);
 const toggle=async(list:'favorite'|'wishlist')=>{if(!value||busy)return;const gen=generation.current;setBusy(true);setError(false);const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),10000);try{const r=await fetch('/api/shelf',{method:'POST',signal:abort.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify({expressionId:id,list,saved:!value[list]})});const x=await r.json();if(!r.ok||!x.ok)throw Error();if(gen===generation.current)setValue(x.value);}catch{if(gen===generation.current)setError(true);}finally{clearTimeout(timer);if(gen===generation.current)setBusy(false);}};
 return <div className="shelf-controls" aria-label="Keep this whisky"><div><button type="button" disabled={!value||busy} aria-pressed={value?.favorite} onClick={()=>void toggle('favorite')}>{value?.favorite?'♥ Saved':'♡ Favorite'}</button><button type="button" disabled={!value||busy} aria-pressed={value?.wishlist} onClick={()=>void toggle('wishlist')}>{value?.wishlist?'✓ On wishlist':'+ Wishlist'}</button></div>
  {error&&<p role="alert">{value?'Couldn’t confirm your shelf update. Your previous selection is shown.':'Couldn’t load your saved selections.'} <button type="button" onClick={()=>setRetry(n=>n+1)}>Try again</button></p>}{!value&&!error&&<p className="subtle" role="status">Reading your saved selections…</p>}
 </div>;
}
