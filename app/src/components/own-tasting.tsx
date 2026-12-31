import {PHASES} from '../lib/whisky-data';
import type {OwnTasting} from '../lib/tasting-contract';
export function OwnTastingView({own,labels,headingId="own-tasting-title"}:{own:OwnTasting|null;labels:Record<string,string>;headingId?:string}){
 if(!own)return null;
 return <section className="whisky-section own-tasting" aria-labelledby={headingId}><h2 id={headingId}>Your tasting</h2><p className="number">{own.rating.toFixed(1)} / 10</p>{PHASES.map(p=><div key={p}><h3>{p[0].toUpperCase()+p.slice(1)}</h3>{!!own.picks[p].length&&<p>{own.picks[p].map(id=>labels[id]??'Unavailable flavour').join(' · ')}</p>}{own.words[p]&&<p className="own-tasting-words">{own.words[p]}</p>}</div>)}</section>;
}
