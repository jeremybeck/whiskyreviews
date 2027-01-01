import {FriendTastings} from './friend-tastings';
import type {FriendsData} from '../lib/friends';
import Link from 'next/link';
import type {CSSProperties} from 'react';
import {dominantFamily,type WhiskyData} from '../lib/whisky-data';
import {allTastingsUrl,tastingsWhiskyUrl,type TastingsView} from '../lib/tastings-navigation';
import {TastingRows} from './tasting-rows';
const title='Every glass tells a story.';
function Heading({count}:{count?:number}){return <header className="all-tastings-heading"><p className="eyebrow">In good company</p><h1>{title}</h1><p className="subtle">{count===undefined?'Reddit archive':`${count.toLocaleString('en-US')} ${count===1?'tasting':'tastings'} · Reddit archive`}</p></header>;}
export function AllTastings({data,view,friends=null,friendsUnavailable=false}:{data:WhiskyData;view:TastingsView;friends?:FriendsData|null;friendsUnavailable?:boolean}){
 const family=dominantFamily(data);
 return <div className="tastings-backdrop" style={{'--whisky-family':family?`var(--flavor-${family})`:'transparent'} as CSSProperties}><main className="all-tastings">
  <Link className="catalog-back" href={tastingsWhiskyUrl(data.id,view)}>← {data.name}</Link>
  <Heading count={data.tastingCount}/>
  <nav className="tasting-source" aria-label="Tasting source">{(['all','reddit','friends'] as const).map(source=><Link key={source} aria-current={view.source===source?'page':undefined} href={allTastingsUrl(data.id,view,{source,after:'',friendsAfter:''})}>{source==='all'?'All':source==='friends'?'Friends':'Reddit'}</Link>)}</nav>
  <section aria-labelledby="all-tastings-list-title" className="all-tastings-list"><h2 id="all-tastings-list-title" className="sr-only">Tastings</h2>
   {view.source!=='reddit'&&<div className="friends-list">{friendsUnavailable?<p role="alert">Friends’ tastings are unavailable. Please try again.</p>:friends?.rows.length?<FriendTastings rows={friends.rows} labels={friends.labels}/>:<p className="subtle" role="status">No friends have tasted this yet.</p>}
    <nav className="tasting-pagination" aria-label="Friends tasting pages">{view.friendsAfter&&<Link href={allTastingsUrl(data.id,view,{friendsAfter:''})}>First friends’ tastings</Link>}{friends?.next&&<Link href={allTastingsUrl(data.id,view,{friendsAfter:friends.next})}>More friends’ tastings →</Link>}</nav></div>}
   {view.source!=='friends'&&<><article className="reddit-archive" aria-label="Reddit archive"><span className="source-badge">Reddit</span><h2>From the Reddit archive</h2><p className="subtle">{data.tastingCount} tastings form the archive fingerprint.</p></article>
   {!data.reviews.length?<p role="status" className="subtle">{view.after?'No tastings on this page.':'No tastings yet.'}</p>:<TastingRows data={data}/>}
   <nav className="tasting-pagination" aria-label="Tasting pages">{view.after&&<Link href={allTastingsUrl(data.id,view,{after:''})}>First tastings</Link>}{data.hasMore&&<Link href={allTastingsUrl(data.id,view,{after:data.nextCursor!})}>More tastings →</Link>}</nav>
   </>}
  </section>
 </main></div>;
}
export function AllTastingsState({kind,backHref='/',retryHref='',backLabel='← Discover'}:{kind:'loading'|'error'|'not_loaded';backHref?:string;retryHref?:string;backLabel?:string}){
 return <main className="all-tastings"><Link className="catalog-back" href={backHref}>{backLabel}</Link><Heading/>
  {kind==='loading'?<section aria-busy="true" aria-label="Tastings"><p role="status">Loading tastings…</p>{[1,2,3].map(i=><div key={i} className="tasting-skeleton" aria-hidden="true"/>)}</section>:kind==='error'?<div role="alert"><p>Couldn’t load tastings.</p><a className="catalog-back" href={retryHref}>Try again</a></div>:<p role="status">Catalog not loaded yet.</p>}
 </main>;
}
