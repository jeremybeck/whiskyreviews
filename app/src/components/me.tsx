'use client';
import {useEffect,useState,type ReactNode,type CSSProperties} from 'react';
import {useRouter} from 'next/navigation';
import {Fingerprint} from './flavour-profile';
import {NameAction} from './name-action';
import {printData,meanMentionPercent} from '../lib/member-print';
import {FAMILIES} from '../lib/whisky-data';
import type {NotebookIdentity} from '../lib/me-store';
import {NAME_MESSAGES,nameLength,validateMemberName} from '../lib/member-name';
import {applyDeviceTheme,deviceTheme,type DeviceTheme} from '../lib/device-theme';
import {tabKeys} from './tasting-picker';
const themes=['system','light','dark'] as const;
export function Me({displayName,identity,children}:{displayName:string;identity:NotebookIdentity|null;children:ReactNode}){
 const router=useRouter(),[name,setName]=useState(displayName),[savedName,setSavedName]=useState(displayName),[attempted,setAttempted]=useState(false),[saving,setSaving]=useState(false),[saved,setSaved]=useState(false),[failure,setFailure]=useState(''),[theme,setTheme]=useState<DeviceTheme>('system');
 useEffect(()=>{const sync=()=>setTheme(deviceTheme(document.documentElement.dataset.theme));sync();window.addEventListener('storage',sync);return()=>window.removeEventListener('storage',sync);},[]);
 const parsed=validateMemberName({displayName:name}),error=attempted&&!parsed.ok?NAME_MESSAGES[parsed.error]:failure,count=nameLength(name);
 const chooseTheme=(t:DeviceTheme)=>{applyDeviceTheme(t);setTheme(t);};
 const top=identity?[...FAMILIES].sort((a,b)=>meanMentionPercent(identity.snapshot,b)-meanMentionPercent(identity.snapshot,a)||FAMILIES.indexOf(a)-FAMILIES.indexOf(b))[0]:'peaty';
 return <main className={`me-shell${count>40?' me-name-long':''}`}>
  <header><p className="eyebrow">Your notebook</p><h1>Good taste, {savedName}.</h1></header>
  {identity?<><div className="me-print" style={{'--me-family':`var(--flavor-${top})`} as CSSProperties}><Fingerprint data={{...printData(identity.snapshot),name:savedName}} size={200} showDetails={false}/></div><p className="me-count subtle">{identity.snapshot.total.toLocaleString('en-US')} {identity.snapshot.total===1?'tasting':'tastings'} · {identity.ratedCount.toLocaleString('en-US')} {identity.ratedCount===1?'rating':'ratings'}</p></>:<p role="status" className="subtle">Couldn’t load your print. Reload to try again.</p>}
  <form className="me-name-form" noValidate onSubmit={async event=>{
   event.preventDefault();if(saving)return;setAttempted(true);setSaved(false);setFailure('');if(!parsed.ok)return;setSaving(true);
   const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),10000);
   try{const response=await fetch('/api/me',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({displayName:name}),signal:abort.signal}),result=await response.json();
    if(!response.ok||!result.ok){setFailure(result.error in NAME_MESSAGES?NAME_MESSAGES[result.error as keyof typeof NAME_MESSAGES]:result.error==='RATE_LIMITED'?'Too many saves. Wait a minute and try again.':'Couldn’t save your name. Please try again.');return;}
    setName(result.value.displayName);setSavedName(result.value.displayName);setSaved(true);setAttempted(false);router.refresh();
   }catch{setFailure('Couldn’t save your name. Please try again.');}finally{clearTimeout(timer);setSaving(false);}
  }}>
   <label htmlFor="member-name">Display name</label><input id="member-name" name="displayName" autoComplete="nickname" value={name} disabled={saving} aria-invalid={!!error} aria-describedby={[count>=35?'member-name-count':'',error?'member-name-error':''].filter(Boolean).join(' ')||undefined} onChange={event=>{setName(event.target.value);setSaved(false);setFailure('');}}/>
   {count>=35&&<p id="member-name-count" className="name-count number subtle">{count} / 40</p>}
   {error&&<p id="member-name-error" className="name-error" role="alert">{error}</p>}
   <NameAction enabled={count>40} saving={saving}/>
   {saved&&<p className="subtle" role="status">Name saved.</p>}
  </form>
  <section className="me-theme" aria-labelledby="theme-title"><h2 id="theme-title">Theme</h2><div className="me-theme-tabs" role="tablist" aria-label="Theme preference" onKeyDown={event=>tabKeys(event,themes,theme,t=>chooseTheme(t as DeviceTheme))}>{themes.map(t=><button key={t} type="button" role="tab" id={`theme-${t}`} aria-controls="theme-panel" aria-selected={theme===t} tabIndex={theme===t?0:-1} onClick={()=>chooseTheme(t)}>{t[0].toUpperCase()+t.slice(1)}</button>)}</div><div role="tabpanel" id="theme-panel" aria-labelledby={`theme-${theme}`}><p className="subtle">Saved on this device.</p></div></section>
  {children}
 </main>;
}
