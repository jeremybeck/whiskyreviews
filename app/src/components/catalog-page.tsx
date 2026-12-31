import Link from 'next/link';
import type {CSSProperties} from 'react';
import { signOut } from '../auth';
import { getCatalog } from '../lib/catalog-runtime';
import { catalogUrl, type CatalogInput } from '../lib/catalog-navigation';
import { FAMILIES } from '../lib/whisky-data';
import { CatalogList } from './catalog-list';
import { CatalogSearchForm } from './catalog-search-form';
const title=(s:string)=>s[0].toUpperCase()+s.slice(1);
export async function CatalogPage({input,name,email}:{input:CatalogInput;name?:string|null;email?:string|null}){
 const result=await getCatalog(input);
 return <main className="catalog-shell"><a className="catalog-skip" href="#catalog-results">Skip to results</a>
  {input.mode==='search'?<><Link className="catalog-back" href="/">← Discover</Link><h1>Search results</h1></>:<header><p className="eyebrow">Your tasting notebook{name?` · ${name}`:''}</p><h1>What&apos;s your kind of whisky?</h1><p className="subtle">A name or a flavour. Start wherever the glass takes you.</p></header>}
  <CatalogContent input={input} result={result}/>
  {input.mode==='discover'&&<footer className="catalog-footer"><div><p className="subtle">Signed in with Google</p>{email&&<p>{email}</p>}</div><form data-tasting-sign-out action={async()=>{'use server';await signOut({redirectTo:'/'});}}><button className="catalog-quiet-button" type="submit">Sign out</button></form></footer>}
 </main>;
}
function CatalogContent({input,result}:{input:CatalogInput;result:Awaited<ReturnType<typeof getCatalog>>}){
 const discover=input.mode==='discover';
 const heading=discover?`${input.family?title(input.family)+', ':''}${input.sort==='a-z'?'A–Z':input.family?'most tasted':'Most tasted'}`:'Results';
 return <>
  <CatalogSearchForm key={input.q} q={input.q} disabled={result.state==='not_loaded'} clearHref={discover?catalogUrl(input,{q:''}):'/'}/>
  {discover&&result.state!=='not_loaded'&&<><section aria-labelledby="catalog-family-title"><h2 id="catalog-family-title">Follow a flavour</h2><div className="catalog-families" role="group" aria-label="Browse flavour families">{FAMILIES.map(f=><Link key={f} className="catalog-family" style={{'--catalog-family':`var(--flavor-${f})`} as CSSProperties} aria-current={input.family===f?'true':undefined} href={catalogUrl(input,{family:input.family===f?'':f,after:''})}><span aria-hidden="true" className="family-dot" style={{background:`var(--flavor-${f})`}}/>{title(f)}</Link>)}</div></section>
   <nav className="catalog-sort" aria-label="Catalog order">{(['most-tasted','a-z'] as const).map(sort=><Link key={sort} aria-current={input.sort===sort?'page':undefined} href={catalogUrl(input,{sort,after:''})}>{sort==='a-z'?'A–Z':'Most tasted'}</Link>)}</nav></>}
  <section id="catalog-results" tabIndex={-1} aria-labelledby="catalog-results-title"><h2 id="catalog-results-title">{heading}</h2>
   {result.state==='not_loaded'?<p role="status">The catalog isn&apos;t loaded yet. Check back soon.</p>:result.state==='error'?<div role="alert"><p>Couldn’t load whiskies.</p><a className="catalog-back" href={catalogUrl(input)}>Try again</a></div>:<>
    {result.restarted&&<p role="status">The list changed. Starting from the top.</p>}
    {result.closeNames&&<p className="subtle">No exact match for ‘{input.q}’. Showing close names.</p>}
    {result.rows.length?<CatalogList rows={result.rows} input={input} resetPosition={result.restarted}/>:discover?<><p>No whisky leans {input.family||'that way'} yet.</p>{input.family&&<Link className="catalog-back" href={catalogUrl(input,{family:'',after:''})}>Clear filter</Link>}</>:<><p>No whisky called ‘{input.q}’. Try a distillery name.</p><Link className="catalog-back" href="/">Search again</Link></>}
    {result.capped&&<p className="subtle">Showing the top 25. Add a word to narrow it.</p>}
    {result.nextCursor&&<Link className="catalog-more" href={catalogUrl(input,{after:result.nextCursor})}>Show more</Link>}
   </>}
  </section>
 </>;
}
