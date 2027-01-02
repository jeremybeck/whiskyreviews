import {cleanRedditExcerpt} from '../lib/clean-reddit-excerpt';
import {PHASES,originalPost,type WhiskyData} from '../lib/whisky-data';
const number=(n:number)=>n.toLocaleString('en-US',{maximumFractionDigits:2});
// One projection of the existing archive rows. Stored scores/scales/text stay unchanged.
export function TastingRows({data}:{data:Pick<WhiskyData,'reviews'|'labels'>}){
 return <>{data.reviews.map(({doc,release})=>{
  const url=originalPost(doc.permalink),excerpt=cleanRedditExcerpt(doc.quote_excerpt);
  const releaseFacts=release?[release.batch?`Batch ${release.batch}`:null,release.vintage_year?`Vintage ${release.vintage_year}`:null,release.bottling_year?`Bottled ${release.bottling_year}`:null,release.abv!==null&&release.abv!==undefined?`${release.abv}% ABV`:null].filter(Boolean).join(' · '):'';
  return <article className="tasting-row" key={doc.review_id}>
   <header><h3>{doc.reviewer?`u/${doc.reviewer.replace(/^u\//,'')}`:'Reviewer unavailable'}</h3>{doc.rating?<p className="number">{number(doc.rating.score)} on {number(doc.rating.scale_min)}–{number(doc.rating.scale_max)}</p>:<p className="subtle">No accepted rating</p>}</header>
   <span className="source-badge">Reddit</span>
   {releaseFacts&&<p className="subtle">{releaseFacts}</p>}
   <ul className="tasting-picks">{PHASES.filter(p=>doc.picks[p]?.length).map(p=><li key={p}>{p}: {doc.picks[p].map(id=>data.labels[id]??'Unlabelled note').join(', ')}</li>)}</ul>
   {excerpt.length>0&&<blockquote data-reddit-excerpt>“{excerpt.map((part,i)=><span key={i} data-excerpt-label={part.label||undefined}>{part.text}</span>)}”</blockquote>}
   {url&&<a className="original-link" href={url} target="_blank" rel="noopener noreferrer">Open original post<span className="sr-only"> by {doc.reviewer??'unknown reviewer'} (new tab)</span></a>}
  </article>;
 })}</>;
}
