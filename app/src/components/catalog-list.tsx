"use client";
import { useEffect } from 'react';
import { Fingerprint } from './flavour-profile';
import { ratingText } from '../lib/pooled-rating';
import { catalogPosition, catalogUrl, type CatalogInput } from '../lib/catalog-navigation';
import type { CatalogCard } from '../lib/catalog-reader';
export function CatalogList({rows,input,resetPosition=false}:{rows:CatalogCard[];input:CatalogInput;resetPosition?:boolean}){
 useEffect(()=>{
  if(resetPosition){window.scrollTo({top:0,behavior:'instant'});return;}
  const position=catalogPosition(window.location.hash);if(!position)return;
  let cancelled=false,frame=0;void document.fonts.ready.then(()=>{if(!cancelled)frame=requestAnimationFrame(()=>{
   const target=document.getElementById('catalog-row-'+position.row);target?.focus({preventScroll:true});
   if(position.y!==undefined)window.scrollTo({top:position.y,behavior:'instant'});else target?.scrollIntoView({block:'center',behavior:'instant'});
  });});return()=>{cancelled=true;cancelAnimationFrame(frame);};
 },[resetPosition]);
 return <ul className="catalog-rows" aria-label={input.mode==='search'?'Best matches':'Whiskies'}>{rows.map(row=>{
  const count=`${row.tastingCount.toLocaleString('en-US')} ${row.tastingCount===1?'tasting':'tastings'}`;
  const meta=[...row.meta,...(row.tastingCount<5?['Early read']:[]),count,...(row.pooledRating?[`${ratingText(row.pooledRating.value)} / 5 (${row.pooledRating.n.toLocaleString('en-US')} ${row.pooledRating.n===1?'rating':'ratings'})`]:[])].join(' · ');
  const from=catalogUrl(input,resetPosition?{after:''}:{})+'#catalog-row-'+encodeURIComponent(row.id);
  return <li key={row.id}><a id={'catalog-row-'+encodeURIComponent(row.id)} className="catalog-row" href={`/whisky/${encodeURIComponent(row.id)}?from=${encodeURIComponent(from)}`} onClick={event=>{
   const origin=(resetPosition?catalogUrl(input,{after:''}):window.location.pathname+window.location.search)+'#'+new URLSearchParams({row:row.id,y:String(Math.round(window.scrollY))});
   event.currentTarget.href=`/whisky/${encodeURIComponent(row.id)}?from=${encodeURIComponent(origin)}`;
  }}><span className="catalog-mini" aria-hidden="true"><Fingerprint data={row} size={48} showDetails={false} /></span><span><span className="catalog-row-name">{row.name}</span><span className="catalog-row-meta">{meta}</span></span></a></li>;
 })}</ul>;
}
