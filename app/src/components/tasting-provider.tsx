'use client';
import {createContext,useContext,useEffect,useState,type ReactNode} from 'react';
import {usePathname} from 'next/navigation';
import Link from 'next/link';
import {clearTastingDrafts} from '../lib/tasting-draft';
import {TastingSheet} from './tasting-sheet';
import {Fingerprint} from './flavour-profile';
import type {WhiskyData} from '../lib/whisky-data';
import {TastingReveal} from './tasting-reveal';
import type {TastingReveal as Reveal} from '../lib/member-print';
import {TastingEditor} from './tasting-editor';
import type {TastingContext} from '../lib/tasting-contract';
const Actions=createContext<(id?:string,tried?:boolean)=>void>(()=>{});
export const useTastingActions=()=>useContext(Actions);
export function TastingProvider({children}:{children:ReactNode}){
 const pathname=usePathname(),[open,setOpen]=useState<string|null>(null),[context,setContext]=useState<TastingContext|null>(null),[error,setError]=useState(false),[notice,setNotice]=useState('');
 const [reveal,setReveal]=useState<{id:string;name:string;value:Reveal;diary:boolean}|null>(null);
 useEffect(()=>{setReveal(null);},[pathname]);
 useEffect(()=>{const restored=(event:PageTransitionEvent)=>{if(event.persisted)setReveal(null);};window.addEventListener('pageshow',restored);return()=>window.removeEventListener('pageshow',restored);},[]);
 const [fromWishlist,setFromWishlist]=useState(false);
 const visible=pathname==='/for-you'||pathname==='/me'||pathname==='/shelf'||pathname==='/'||pathname==='/search'||pathname.startsWith('/whisky/');
 useEffect(()=>{if(!visible){setOpen(null);setContext(null);setNotice('');}},[visible]);
 useEffect(()=>{try{const raw=sessionStorage.getItem('drammerly:tasting-notice');if(raw){sessionStorage.removeItem('drammerly:tasting-notice');const saved=JSON.parse(raw);if(saved.path===pathname&&['Tasting saved','Tasting deleted','Moved to My tastings'].includes(saved.message))setNotice(saved.message);}}catch{}},[pathname]);
 useEffect(()=>{const signOut=(event:Event)=>{if(event.target instanceof HTMLFormElement&&event.target.hasAttribute('data-tasting-sign-out'))try{clearTastingDrafts(localStorage);}catch{}};document.addEventListener('submit',signOut,true);return()=>document.removeEventListener('submit',signOut,true);},[]);
 const begin=(id?:string,tried=false)=>{setFromWishlist(tried);setReveal(null);setNotice('');setError(false);setContext(null);setOpen(id??'');};
 useEffect(()=>{if(!open)return;const abort=new AbortController();setError(false);setContext(null);void fetch(`/api/tastings?expression=${encodeURIComponent(open)}`,{signal:abort.signal,cache:'no-store'}).then(r=>r.json()).then(r=>{if(!abort.signal.aborted){if(r.ok)setContext(r.value);else setError(true);}}).catch(()=>{if(!abort.signal.aborted)setError(true);});return()=>abort.abort();},[open]);
 const close=()=>{setOpen(null);setContext(null);};
 return <Actions value={begin}><div className={visible?'has-tasting-bar':''}>{reveal?<TastingReveal onForYou={()=>setReveal(null)} value={reveal.value} name={reveal.name} actionLabel={reveal.diary?'Back to My tastings':'Back to the whisky'} onClose={()=>{const path=reveal.diary?'/shelf?tab=diary':`/whisky/${encodeURIComponent(reveal.id)}`;if(reveal.diary)try{sessionStorage.setItem('drammerly:tasting-notice',JSON.stringify({path:'/shelf',message:'Moved to My tastings'}));}catch{}setReveal(null);window.location.replace(path);}}/>:children}</div>
  {visible&&<div className="staged-bar"><nav aria-label="Main navigation"><Link href="/" onClick={()=>setReveal(null)} aria-current={!reveal&&pathname==='/'?'page':undefined}><span aria-hidden="true">⌕</span>Discover</Link><Link className="staged-for-you" href="/for-you" onClick={()=>setReveal(null)} aria-current={!reveal&&pathname==='/for-you'?'page':undefined}><span aria-hidden="true">✦</span>For you</Link><button type="button" className="staged-taste" onClick={()=>{const match=pathname.match(/^\/whisky\/([^/]+)$/);begin(match?decodeURIComponent(match[1]):undefined);}}><span aria-hidden="true">＋</span>Taste</button><Link href="/shelf" className="staged-shelf" onClick={()=>setReveal(null)} aria-current={!reveal&&pathname==='/shelf'?'page':undefined}><span aria-hidden="true">▤</span>Shelf</Link><Link href="/me" className="staged-me" onClick={()=>setReveal(null)} aria-current={!reveal&&pathname==='/me'?'page':undefined}><span aria-hidden="true">◯</span>Me</Link></nav></div>}
  {notice&&<p className="tasting-notice" role="status">{notice}</p>}
  {open===''&&<WhichWhisky onChoose={begin} onClose={close}/>}
  {open&&(!context?<TastingSheet full title="Write a tasting" description={error?'Couldn’t load this bottle. Please close and try again.':'Reading your tasting…'} onClose={close}><div className="tasting-sheet-body"><p role={error?'alert':'status'}>{error?'Your saved tasting has not been changed.':'Loading tasting…'}</p></div></TastingSheet>:<TastingEditor key={`${context.memberKey}:${context.expressionId}`} context={context} fromWishlist={fromWishlist} onClose={close} onSaved={(id,deleted,value)=>{const name=context.name;close();if(!deleted&&value){setReveal({id,name,value,diary:fromWishlist});return;}const path=`/whisky/${encodeURIComponent(id)}`;try{sessionStorage.setItem('drammerly:tasting-notice',JSON.stringify({path,message:deleted?'Tasting deleted':'Tasting saved'}));}catch{}window.location.assign(path);}}/>)}
 </Actions>;
}
function WhichWhisky({onChoose,onClose}:{onChoose:(id:string)=>void;onClose:()=>void}){
 const [q,setQ]=useState(''),[rows,setRows]=useState<{id:string;name:string;tastingCount:number;phases:WhiskyData['phases']}[]>([]),[state,setState]=useState<'loading'|'ready'|'error'>('loading');
 useEffect(()=>{const abort=new AbortController();setState('loading');const timer=setTimeout(()=>{void fetch(`/api/tasting-choices?q=${encodeURIComponent(q)}`,{signal:abort.signal,cache:'no-store'}).then(r=>r.json()).then(r=>{if(!abort.signal.aborted){if(r.ok){setRows(r.value);setState('ready');}else setState('error');}}).catch(()=>{if(!abort.signal.aborted)setState('error');});},150);return()=>{clearTimeout(timer);abort.abort();};},[q]);
 return <TastingSheet title="Which whisky?" description="Pick a bottle for your tasting." onClose={onClose}><div className="tasting-sheet-body"><label htmlFor="tasting-bottle-search">Search whisky or distillery</label><div className="tasting-search"><input id="tasting-bottle-search" value={q} maxLength={256} placeholder="Search whisky or distillery" onChange={e=>setQ(e.target.value)}/>{q&&<button type="button" aria-label="Clear whisky search" onClick={()=>setQ('')}>×</button>}</div>
  {state==='loading'?<p role="status">Finding whiskies…</p>:state==='error'?<p role="alert">Couldn’t load whiskies. Close and try again.</p>:rows.length?<section aria-label={q?'Results':'Recent tastings'}><h2>{q?'Results':'Recent tastings'}</h2><ul className="tasting-choice-list">{rows.map(r=><li key={r.id}><button type="button" onClick={()=>onChoose(r.id)}><span className="catalog-mini" aria-hidden="true"><Fingerprint data={r} size={48} names={false} showDetails={false}/></span><span className="tasting-choice-copy"><span>{r.name}</span><small>{r.tastingCount.toLocaleString('en-US')} tastings</small></span></button></li>)}</ul></section>:<p role="status">{q?`No whisky called ‘${q}’. Try a distillery name.`:'Search for a whisky to start.'}</p>}
 </div></TastingSheet>;
}
