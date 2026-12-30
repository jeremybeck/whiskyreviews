"use client";
import {useState} from 'react';
import {flushSync} from 'react-dom';
export function CatalogSearchForm({q,disabled=false,clearHref='/'}:{q:string;disabled?:boolean;clearHref?:string}){
 const [pending,setPending]=useState(false),[query,setQuery]=useState(q);
 return <><form method="get" action="/search" className="catalog-search" role="search" aria-label="Find a whisky" onSubmit={()=>{
  // Commit feedback before the browser starts the native document navigation.
  flushSync(()=>setPending(true));
 }}>
  <span className="catalog-search-icon" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg></span>
  <label className="sr-only" htmlFor="catalog-query">Search whisky or distillery</label><input id="catalog-query" name="q" type="search" enterKeyHint="search" value={query} onChange={event=>setQuery(event.target.value)} maxLength={256} placeholder="Whisky or distillery…" disabled={disabled}/>
  <button type="submit" className="sr-only" tabIndex={-1} disabled={disabled}>Search</button>
  {query&&<a className="catalog-clear" href={clearHref} aria-label="Clear search">×</a>}
 </form>{pending&&<section className="catalog-loading" aria-busy="true"><h2>Loading whiskies…</h2><p role="status">Reading the catalog.</p>{[1,2,3].map(i=><div key={i} className="catalog-skeleton" aria-hidden="true"/>)}</section>}</>;
}
