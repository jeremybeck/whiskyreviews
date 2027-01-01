"use client";
import { useState, type CSSProperties, type ReactNode } from "react";
import Link from "next/link";
import { PHASES, type Phase, type Family, dominantFamily, type WhiskyData } from "../lib/whisky-data";
import { catalogFrom } from "../lib/catalog-navigation";
import { ratingText } from "../lib/pooled-rating";
import { Fingerprint, FamilyBreakdown, familyButtonId, type PrintSelection } from "./flavour-profile";
import { SimilarWhiskies } from "./similar-whiskies";
import {ShelfControls} from './shelf-controls';
import {useTastingActions} from './tasting-provider';
import {OwnTastingView} from './own-tasting';
import type {OwnTasting} from '../lib/tasting-contract';
import {combinePhases,plotTwist,type FriendsData} from '../lib/friends';
import {FriendTastings,FriendRating} from './friend-tastings';
import { TastingRows } from "./tasting-rows";
import { allTastingsUrl } from "../lib/tastings-navigation";
const number = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 2 });
export function WhiskyExperience({ data, comparison, friends=null,friendsUnavailable=false, own=null, ownLabels, ownUnavailable=false, paged = false, from="/", pageCursor="" }: { data: WhiskyData;comparison?:ReactNode;friends?:FriendsData|null;friendsUnavailable?:boolean; own?:OwnTasting|null;ownLabels?:Record<string,string>;ownUnavailable?:boolean;paged?: boolean;from?:string;pageCursor?:string }) {
  const bars=friends?{...data,phases:combinePhases(data.phases,friends.phases)}:data;
  const twist=friends?plotTwist(data.phases,friends.pagePhases):null;
  const openTasting=useTastingActions();
  const [phase,setPhase]=useState<Phase>("nose");
  const [open,setOpen]=useState<Family|null>(null);
  const [selection,setSelection]=useState<PrintSelection|null>(null);
  const select=(family:Family,nextPhase:Phase)=>{
    setPhase(nextPhase);setSelection({family,phase:nextPhase});
    const mentioned=bars.phases[nextPhase].families[family]>0;setOpen(mentioned ? family : null);
    if(mentioned)requestAnimationFrame(()=>{const button=document.getElementById(familyButtonId(nextPhase,family));button?.scrollIntoView({behavior:"auto",block:"start"});button?.focus({preventScroll:true});});
  };
  const origin=catalogFrom(from);
  const tastingHref=(after="")=>{const params=new URLSearchParams();if(after)params.set('after',after);if(origin!=='/')params.set('from',origin);return `/whisky/${encodeURIComponent(data.id)}${params.size?'?'+params:''}#tastings`;};
  const dominant = dominantFamily(data);
  const top = data.phases.nose.notes.filter((r) => r.level === "descriptor").slice(0,3);
  return <main className="whisky-shell" style={{ "--whisky-family":dominant?`var(--flavor-${dominant})`:"transparent" } as CSSProperties}>
    <nav className="whisky-nav" aria-label="Page"><Link href={origin}>{origin.startsWith("/search?")?"← Back to results":"← Discover"}</Link><a className="fingerprint-guide-link" href={`/fingerprint-guide?from=${encodeURIComponent(`/whisky/${encodeURIComponent(data.id)}`)}`} onClick={event=>{
      // Capture the live pagination/anchor when activated, including same-page changes.
      event.currentTarget.href=`/fingerprint-guide?from=${encodeURIComponent(window.location.pathname+window.location.search+window.location.hash)}`;
    }}>How to read a fingerprint</a></nav>
    <div className="whisky-columns">
      <header className="whisky-hero staged-whisky-hero">
        <p className="eyebrow whisky-facts">{data.facts.join(" · ") || "Expression profile"}</p>
        <h1>{data.name}</h1>
        <div className="header-tasting-link" data-whisky-tasting-action>{own&&<span>Your rating: {own.rating.toFixed(1)} / 10 ·</span>}<button className="tasting-link" type="button" disabled={ownUnavailable} onClick={()=>openTasting(data.id)}>{own?'Edit your tasting':'Write a tasting'}</button></div>
        <div id="whisky-fingerprint" className="hero-print" tabIndex={-1}><Fingerprint data={data} phase={phase} selection={selection} onSelect={select} showDetails={false} /></div>
        {!!top.length && <p className="top-descriptors">{top.map((r)=>r.label).join(" · ")}</p>}
        {dominant && data.phases.nose.total > 0 && <p className="hero-evidence"><span className="family-word">{dominant.charAt(0).toUpperCase()+dominant.slice(1)} to the core:</span> <span className="number">{data.phases.nose.families[dominant]} of {data.phases.nose.total}</span> tastings mention it on the nose.</p>}
        <div className="pooled-rating" role="group" aria-label="Whisky rating">
          {data.pooledRating ? <><p className="pooled-rating-value">{ratingText(data.pooledRating.value)}<span> / 5</span></p><p className="subtle">based on {number(data.pooledRating.n)} {data.pooledRating.n===1?"rating":"ratings"}</p></> : <p className="subtle">No ratings yet</p>}
        </div>
        {friends&&<FriendRating data={friends}/>}
        {data.tastingCount < 5 && <p className="early-read" role="status">Early read: {number(data.tastingCount)} {data.tastingCount===1 ? "tasting" : "tastings"}. A small evidence base.</p>}
        {ownUnavailable&&<p className="subtle">Your tasting is unavailable. Please try again.</p>}
        <ShelfControls id={data.id}/>
      </header>
      <div className="whisky-detail">
        {friends?.total? <p className="subtle">The print shows Reddit tastings. Bars include friends’ tastings.</p>:null}
        {PHASES.some(p=>bars.phases[p].total>0) && <FamilyBreakdown data={bars} phase={phase} open={open} selection={selection} onPhaseChange={p=>{setPhase(p);setOpen(null);setSelection(null);}} onOpenChange={f=>{setOpen(f);setSelection(f ? {family:f,phase} : null);}} />}
        {comparison}
        {twist&&<aside className="friend-plot" role="note" aria-label="Where friends disagree with Reddit"><p className="eyebrow">Plot twist</p><p>{twist.friendN} of {twist.friendTotal} friends found {twist.label.toLowerCase()} on the {twist.phase}. Reddit: {twist.redditN} of {twist.redditTotal}.</p><p className="subtle">Two sources, two readings. From the friends’ tastings shown below.</p></aside>}
        <OwnTastingView own={own} labels={ownLabels??data.labels}/>
        {(data.reviews.length>0||paged||!!friends?.total)&&<section className="whisky-section" id="tastings" aria-labelledby="tastings-title"><div className="tastings-section-heading"><h2 id="tastings-title">At the table</h2><Link className="original-link" href={allTastingsUrl(data.id,{source:"all",after:"",from:origin,backAfter:pageCursor})}>All tastings →</Link></div>{(data.reviews.length>0||paged)&&<><p className="subtle">Reddit archive · up to 10 tastings per page{paged ? " · continued" : ""}</p>
          {!data.reviews.length && <p>No tastings on this page.</p>}</>}
          {friendsUnavailable?<p role="alert">Friends’ tastings are unavailable. Please try again.</p>:friends?.rows.length?<><FriendTastings rows={friends.rows} labels={friends.labels}/>{friends.next&&<Link className="original-link" href={allTastingsUrl(data.id,{source:'friends',after:'',friendsAfter:friends.next,from:origin,backAfter:pageCursor})}>More friends’ tastings →</Link>}</>:<p className="subtle">No friends have tasted this yet.</p>}
          {(data.reviews.length>0||paged)&&<><TastingRows data={data}/>
          <nav className="tasting-pagination" aria-label="Tasting pages">{paged && <Link href={tastingHref()}>First tastings</Link>}{data.hasMore && <Link href={tastingHref(data.nextCursor!)}>More tastings →</Link>}</nav></>}
        </section>}
        <SimilarWhiskies rows={data.related}/>
      </div>
    </div>
  </main>;
}
