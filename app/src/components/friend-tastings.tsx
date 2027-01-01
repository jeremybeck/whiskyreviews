import {PHASES} from '../lib/whisky-data';
import type {FriendTasting,FriendsData} from '../lib/friends';
export function FriendTastings({rows,labels}:{rows:FriendTasting[];labels:Record<string,string>}){
 return <>{rows.map(row=><article className="friend-tasting tasting-row" key={row.id}><header><h3><span className="friend-initials" aria-hidden="true">{row.initials}</span>{row.name}</h3><p className="number">{row.rating.toFixed(1)} / 10</p></header><span className="source-badge friend-badge">Friend</span><p className="subtle"><time dateTime={row.createdAt}>{new Date(row.createdAt).toLocaleDateString('en-GB',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'})}</time></p>
  {PHASES.map(p=><div key={p}>{(row.picks[p].length>0||row.words[p])&&<><h4>{p[0].toUpperCase()+p.slice(1)}</h4>{!!row.picks[p].length&&<p>{row.picks[p].map(id=>labels[id]??'Unavailable flavour').join(' · ')}</p>}{row.words[p]&&<p>{row.words[p]}</p>}</>}</div>)}
 </article>)}</>;
}
export function FriendRating({data}:{data:FriendsData}){return data.total?<p className="friend-rating" data-friend-rating>{data.total===1?data.rows[0]?.name??'Whisky friend':'Friends'}: {(data.ratingTenths/10).toFixed(1)} / 10{data.total>1?` · ${data.total} tastings`:''}</p>:null;}
