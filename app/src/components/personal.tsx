'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {Fingerprint} from './flavour-profile';
import {useTastingActions} from './tasting-provider';
import {printData} from '../lib/member-print';
import {seedBottle,leadingFamily,type PersonalPage} from '../lib/personal-scorer';
import type {SimilarityBottle} from '../lib/whisky-similarity';
import {validateMemberName,NAME_MESSAGES} from '../lib/member-name';
type Payload={page:PersonalPage;preview:SimilarityBottle;pool:SimilarityBottle[];picks:string[]};
function usePersonal(){
 const [data,setData]=useState<Payload|null>(null),[error,setError]=useState(false),[retry,setRetry]=useState(0);
 useEffect(()=>{const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),10000);let active=true;setData(null);setError(false);
  void fetch('/api/profile',{cache:'no-store',signal:abort.signal}).then(r=>r.json()).then(r=>{if(!active)return;if(r.ok)setData(r.value);else setError(true);}).catch(()=>{if(active)setError(true);}).finally(()=>clearTimeout(timer));
  return()=>{active=false;clearTimeout(timer);abort.abort();};
 },[retry]);return {data,error,retry:()=>setRetry(n=>n+1)};
}
export function FirstOpen({name:initialName}:{name:string}){
 const {data,error,retry}=usePersonal(),[selected,setSelected]=useState<string[]>([]),[name,setName]=useState(initialName),[q,setQ]=useState(''),[limit,setLimit]=useState(9),[saving,setSaving]=useState(false),[failure,setFailure]=useState('');
 useEffect(()=>{if(data)setSelected(data.picks);},[data]);
 const seeds=data?.pool.filter(b=>selected.includes(b.id))??[],preview=seedBottle(seeds),lean=leadingFamily(preview);
 const pool=(data?.pool??[]).filter(b=>(b.name+' '+b.meta.join(' ')).normalize('NFKC').toLowerCase().includes(q.normalize('NFKC').trim().toLowerCase()));
 const submit=async(skip:boolean)=>{
  if(saving)return;setFailure('');const parsed=validateMemberName({displayName:name});if(!skip&&!parsed.ok){setFailure(NAME_MESSAGES[parsed.error]);return;}setSaving(true);
  const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),10000);
  try{const r=await fetch('/api/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(skip?{skip:true,picks:[]}:{skip:false,picks:selected,displayName:name}),signal:abort.signal}),x=await r.json();if(!r.ok||!x.ok)throw Error();window.location.assign('/for-you');}
  catch{setFailure('Couldn’t save your starting picks. Your choices are still here. Please try again.');setSaving(false);}finally{clearTimeout(timer);}
 };
 return <main className="first-open-shell"><header><p className="eyebrow">Welcome to Drammerly</p><h1>Let&apos;s draw your fingerprint.</h1><p className="subtle">Pick up to three whiskies you love. We’ll start with their shape, then learn from your tastings.</p></header>
  <div className="first-open-print"><Fingerprint data={preview} size={184} showDetails={false}/></div>
  <p className="first-pick-lean">{lean?`Your picks lean ${lean}.`:'Your first mark starts here.'}</p>
  {!!selected.length&&<p className="subtle preview-caption">Preview from {preview.tastingCount.toLocaleString('en-US')} catalog tastings across {selected.length} {selected.length===1?'pick':'picks'}.</p>}
  {!data&&!error&&<p role="status">Reading your starting picks…</p>}
  {error&&<div role="alert"><p>Couldn’t load your starting picks.</p><button type="button" className="catalog-quiet-button" onClick={retry}>Try again</button></div>}
  {data&&<><label htmlFor="first-bottle">Find a bottle</label><input id="first-bottle" type="search" maxLength={256} value={q} placeholder="Whisky or distillery…" onChange={e=>{setQ(e.target.value);setLimit(9);}}/>
   <p className="subtle">{data.pool.length} bottles have enough tastings to pick from. Most tasted first.</p>
   {pool.length?<><div className="first-pick-grid" role="group" aria-label="Starting bottles">{pool.slice(0,limit).map(b=><button type="button" key={b.id} disabled={saving||selected.length===3&&!selected.includes(b.id)} aria-pressed={selected.includes(b.id)} onClick={()=>setSelected(old=>old.includes(b.id)?old.filter(id=>id!==b.id):[...old,b.id])}><span aria-hidden="true"><Fingerprint data={b} size={48} names={false} showDetails={false}/></span><span>{b.name}</span><small>{b.tastingCount.toLocaleString('en-US')} tastings</small></button>)}</div>{pool.length>limit&&<button type="button" className="catalog-quiet-button" onClick={()=>setLimit(n=>n+9)}>More bottles</button>}</>:<p role="status">No bottle called ‘{q}’ in the bottles you can start from. <button type="button" className="catalog-quiet-button" onClick={()=>setQ('')}>Clear search</button></p>}
   <form className="first-name" noValidate onSubmit={e=>{e.preventDefault();void submit(false);}}><label htmlFor="first-name">What should we call you?</label><input id="first-name" autoComplete="nickname" value={name} disabled={saving} aria-describedby={failure?'first-error':undefined} onChange={e=>{setName(e.target.value);setFailure('');}}/>
    <button type="submit" className="action-button" disabled={saving||!selected.length||!name.trim()}>{saving?'Saving…':`Continue with ${selected.length} ${selected.length===1?'pick':'picks'}`}</button>
   </form></>}
  {failure&&<p id="first-error" role="alert">{failure}</p>}
  <button type="button" className="catalog-quiet-button" disabled={saving} onClick={()=>void submit(true)}>Skip for now</button>
 </main>;
}
export function ForYou(){
 const {data,error,retry}=usePersonal(),open=useTastingActions(),p=data?.page,cold=p&&!p.tastingCount&&!p.pickCount;
 return <main className="personal-shell"><header><p className="eyebrow">Whiskeys you may like</p><h1>The next good glass.</h1><p className="subtle">{cold?'Your next glass starts with a little about you. Taste a whisky or pick a few you love, and suggestions will grow from there.':p?p.tastingCount<3?`Based on your ${p.pickCount} ${p.pickCount===1?'pick':'picks'}${p.tastingCount?` and ${p.tastingCount} ${p.tastingCount===1?'tasting':'tastings'}`:''} so far. It sharpens as you taste.`:`Based on your ${p.tastingCount} rated tastings. A little more your kind of whisky.`:'Reading your taste…'}</p></header>
  {!data&&!error&&<p role="status">Reading your whisky picks…</p>}
  {error&&<div role="alert"><p>Couldn’t load your whisky picks.</p><button type="button" className="action-button" onClick={retry}>Try again</button></div>}
  {p&&data&&(cold?<div className="personal-cold"><button type="button" className="action-button" onClick={()=>open()}>Taste a whisky</button><Link className="catalog-quiet-button" href="/first-open">Pick 3 bottles</Link></div>:<>
   <div className="personal-print"><Fingerprint data={p.tastingCount?printData(p.print):data.preview} size={128} showDetails={false}/></div>
   {!p.tastingCount&&<p className="subtle preview-caption">Starting shape from {p.previewTotal.toLocaleString('en-US')} catalog tastings across {p.pickCount} picks.</p>}
   {p.eligibleCount<10&&<p className="subtle">Only {p.eligibleCount} bottles have enough tastings to suggest from right now.</p>}
   {([['familiar','More of what you love'],['sideways','A step sideways']] as const).filter(([key])=>p[key].length).map(([key,title])=><section className="personal-group" key={key}><h2>{title}</h2>{p[key].map(b=><Link className="personal-row" href={`/whisky/${encodeURIComponent(b.id)}`} key={b.id}><span aria-hidden="true"><Fingerprint data={b} size={48} names={false} showDetails={false}/></span><span><span className="personal-row-name">{b.name}</span><span className="personal-row-reason">{b.reason}</span></span></Link>)}</section>)}
   {!p.familiar.length&&!p.sideways.length&&<p role="status">No matching bottles yet. Add flavours to a tasting and your suggestions will grow.</p>}
  </>)}
 </main>;
}
