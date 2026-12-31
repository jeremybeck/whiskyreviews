'use client';
import {Fragment,useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {Fingerprint} from './flavour-profile';
import {OwnTastingView} from './own-tasting';
import {useTastingActions} from './tasting-provider';
import {tabKeys} from './tasting-picker';
import type {ShelfPage,ShelfTab} from '../lib/shelf-contract';
const tabs=['favorites','wishlist','diary'] as const,labels={favorites:'Favorites',wishlist:'Wishlist',diary:'My tastings'};
const empty={favorites:'No favorites yet. Keep a good one close.',wishlist:'Nothing on your wishlist. Tap ＋ on any whisky.',diary:'Your notebook is waiting for its first glass.'};
export function Shelf(){
 const generation=useRef(0);
 const open=useTastingActions(),[tab,setTab]=useState<ShelfTab>('favorites'),[data,setData]=useState<ShelfPage|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState(false),[retry,setRetry]=useState(0),[more,setMore]=useState(false);
 const selectTab=(t:ShelfTab)=>{if(t===tab)return;generation.current++;setTab(t);};
 useEffect(()=>{const t=new URLSearchParams(window.location.search).get('tab');if(t&&tabs.includes(t as ShelfTab))selectTab(t as ShelfTab);},[]);
 useEffect(()=>{const gen=++generation.current;const abort=new AbortController();let disposed=false;const timer=setTimeout(()=>abort.abort(),10000);setMore(false);setData(null);setLoading(true);setError(false);void fetch(`/api/shelf?tab=${tab}`,{cache:'no-store',signal:abort.signal}).then(r=>r.json()).then(r=>{if(!disposed&&gen===generation.current){if(!r.ok)setError(true);else setData(r.value);setLoading(false);}}).catch(()=>{if(!disposed&&gen===generation.current){setError(true);setLoading(false);}}).finally(()=>clearTimeout(timer));return()=>{disposed=true;clearTimeout(timer);generation.current++;abort.abort();};},[tab,retry]);
 const loadMore=async()=>{if(!data?.next||more)return;const gen=generation.current,abort=new AbortController(),timer=setTimeout(()=>abort.abort(),10000);setMore(true);setError(false);try{const r=await fetch(`/api/shelf?tab=${tab}&after=${encodeURIComponent(data.next)}`,{cache:'no-store',signal:abort.signal}),x=await r.json();if(!r.ok||!x.ok)throw Error();if(gen!==generation.current)return;setData(old=>old?{...x.value,rows:[...old.rows,...x.value.rows.filter((r:{id:string})=>!old.rows.some(t=>t.id===r.id))]}:old);}catch{if(gen===generation.current)setError(true);}finally{clearTimeout(timer);if(gen===generation.current)setMore(false);}};
 return <main className="shelf-shell"><header><p className="eyebrow">Keep the good ones close</p><h1>Your shelf.</h1></header>
  <div className="shelf-tabs" role="tablist" aria-label="Your shelf" onKeyDown={e=>tabKeys(e,tabs,tab,t=>selectTab(t as ShelfTab))}>{tabs.map(t=><button key={t} type="button" role="tab" id={`shelf-${t}-tab`} aria-controls="shelf-panel" aria-selected={tab===t} tabIndex={tab===t?0:-1} onClick={()=>selectTab(t)}>{labels[t]}</button>)}</div>
  <section id="shelf-panel" role="tabpanel" aria-labelledby={`shelf-${tab}-tab`}>
   {loading&&<p role="status">Reading {labels[tab].toLowerCase()}…</p>}
   {error&&<div className="shelf-error" role="alert"><p>Couldn’t load {labels[tab].toLowerCase()}. Please try again.</p><button type="button" className="action-button" onClick={()=>data?void loadMore():setRetry(n=>n+1)}>Try again</button></div>}
   {data&&!data.rows.length&&<div className="shelf-empty"><p>{empty[tab]}</p>{tab==='diary'?<button type="button" className="action-button" onClick={()=>open()}>Write a tasting</button>:<Link className="action-button" href="/">Find a whisky</Link>}</div>}
   {data&&<div className={tab==='favorites'?'shelf-grid':'shelf-rows'}>{data.rows.map((row,index)=><Fragment key={row.id}>{tab==='diary'&&row.own&&row.own.createdAt.slice(0,7)!==data.rows[index-1]?.own?.createdAt.slice(0,7)&&<h2 className="shelf-month">{new Date(row.own.createdAt).toLocaleDateString('en-GB',{month:'long',year:'numeric',timeZone:'UTC'})}</h2>}<article className={tab==='favorites'?'shelf-tile':'shelf-row'}>
    <Link href={`/whisky/${encodeURIComponent(row.id)}`} className="shelf-bottle"><span aria-hidden="true"><Fingerprint data={row} size={tab==='favorites'?64:48} names={false} showDetails={false}/></span><span className="shelf-bottle-copy"><span>{row.name}</span>{tab!=='diary'&&<small>{tab!=='favorites'&&(row.meta?.join(' · ')||'')}{tab!=='favorites'&&!!row.meta?.length?' · ':''}{row.tastingCount>0&&row.tastingCount<5?'Early read: ':''}{row.tastingCount.toLocaleString('en-US')} {row.tastingCount===1?'tasting':'tastings'}</small>}</span></Link>
    {tab==='wishlist'&&<button type="button" className="shelf-quiet" onClick={()=>open(row.id,true)}>Tried {row.name}? Write a tasting</button>}
    {tab==='diary'&&row.own&&<><p className="subtle"><time dateTime={row.own.createdAt}>{new Date(row.own.createdAt).toLocaleDateString('en-GB',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'})}</time> · You</p><OwnTastingView own={row.own} labels={data.labels} headingId={`shelf-tasting-${encodeURIComponent(row.own.id)}`}/><button type="button" className="shelf-quiet" onClick={()=>open(row.id)}>Edit tasting</button></>}
   </article></Fragment>)}</div>}
   {data?.next&&<button type="button" className="action-button shelf-more" disabled={more} onClick={()=>void loadMore()}>{more?'Loading…':'More whiskies'}</button>}
  </section>
 </main>;
}
